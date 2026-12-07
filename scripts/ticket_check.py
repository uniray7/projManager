#!/usr/bin/env python3
"""Ticket 檢查：request、epic 有沒有寫清楚；story 標記 done 前有沒有留 PR 或文件。

兩段式：
    python scripts/ticket_check.py collect [--since 1d|7d|YYYY-MM-DD]   # 抓 Jira、做規則檢查
    （AI 依 /ticket-check skill 判讀描述是否寫清楚，寫 data/checks/<日期>-review.yaml）
    python scripts/ticket_check.py report [--date YYYY-MM-DD]          # 合併結果，產生 data/checks/<日期>.md

規則（字數、期限、連結、PR／文件網址）由程式檢查；「寫得清不清楚」由 AI 對照 config.yaml 的 checklist 判讀。
AI 判讀過的結果記在 data/checks/reviewed.json，描述沒改就不再重看。
輸出只有 ticket，不含人名。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pm  # noqa: E402

ROOT = pm.ROOT
URL_RE = re.compile(r"https?://[^\s|\]\[<>\"'(){}]+")
DESC_LIMIT = 3000  # 給 AI 判讀的描述最多幾個字


# ---------------------------------------------------------------- 資料來源

class JiraSource:
    """從 Jira 抓檢查需要的 ticket。"""

    def __init__(self, client: Any, profile: dict, config: dict):
        self.c = client
        jcfg = config.get("jira") or {}
        self.req_project = jcfg.get("request_project")
        self.team_project = jcfg.get("team_project")
        link = profile.get("story_epic_link") or {}
        self.epic_field = link.get("field") or (profile.get("fields") or {}).get("epic_link") or "parent"
        self.resolved_source = profile.get("resolved_source", "resolutiondate")
        names = profile.get("epic_type_names") or ["Epic"]
        self.epic_types = "(" + ", ".join(f'"{n}"' for n in names) + ")"
        self.base_fields = ["summary", "description", "status", "duedate", "created", "updated",
                            "issuelinks", "labels", "issuetype"]
        self._dev_status_ok = True

    def open_requests(self) -> list[dict]:
        jql = f'project = "{self.req_project}" AND statusCategory != Done ORDER BY created ASC'
        return list(self.c.search(jql, self.base_fields))

    def open_epics(self) -> list[dict]:
        jql = f'project = "{self.team_project}" AND issuetype in {self.epic_types} AND statusCategory != Done ORDER BY created ASC'
        return list(self.c.search(jql, self.base_fields))

    def story_count(self, epic_key: str) -> int:
        if self.epic_field == "parent":
            cond = f"parent = {epic_key}"
        else:
            cond = f"cf[{self.epic_field.split('_')[-1]}] = {epic_key}"
        return self.c.count(f'project = "{self.team_project}" AND {cond}')

    def done_stories(self, since: dt.date) -> list[dict]:
        if self.resolved_source == "changelog":
            when = f'status CHANGED AFTER "{since.isoformat()}"'
        else:
            when = f'resolved >= "{since.isoformat()}"'
        jql = (f'project = "{self.team_project}" AND issuetype not in {self.epic_types} AND statusCategory = Done '
               f'AND {when} ORDER BY resolved ASC')
        fields = self.base_fields + ["comment", "attachment", "resolutiondate", "parent"]
        if self.epic_field != "parent":
            fields.append(self.epic_field)
        return list(self.c.search(jql, fields))

    def remote_links(self, key: str) -> list[dict]:
        try:
            return self.c.get(f"/rest/api/2/issue/{key}/remotelink") or []
        except Exception:  # noqa: BLE001 - 沒權限或沒有這個 API 時，當作沒有 remote link
            return []

    def dev_status_prs(self, issue: dict) -> int | None:
        """Jira development 面板的 PR 數；沒串 git 或沒這個 API 時回傳 None。"""
        if not self._dev_status_ok:
            return None
        try:
            body = self.c.get("/rest/dev-status/1.0/issue/summary", issueId=issue.get("id"))
            return int(body["summary"]["pullrequest"]["overall"]["count"])
        except Exception:  # noqa: BLE001
            self._dev_status_ok = False
            return None

    def epic_of(self, fields: dict) -> str | None:
        if self.epic_field != "parent" and fields.get(self.epic_field):
            return str(fields[self.epic_field])
        return (fields.get("parent") or {}).get("key")


class FixtureSource:
    """測試與 demo 用：從 JSON 檔讀取，格式與 Jira REST API 的回應相同。"""

    def __init__(self, path: Path):
        with open(path, encoding="utf-8") as f:
            self.d = json.load(f)
        self.epic_field = self.d.get("epic_field", "customfield_10008")

    def open_requests(self) -> list[dict]:
        return self.d.get("requests", [])

    def open_epics(self) -> list[dict]:
        return self.d.get("epics", [])

    def story_count(self, epic_key: str) -> int:
        return int((self.d.get("story_counts") or {}).get(epic_key, 0))

    def done_stories(self, since: dt.date) -> list[dict]:
        return [i for i in self.d.get("done_stories", [])
                if (i["fields"].get("resolutiondate") or "")[:10] >= since.isoformat()]

    def remote_links(self, key: str) -> list[dict]:
        return (self.d.get("remotelinks") or {}).get(key, [])

    def dev_status_prs(self, issue: dict) -> int | None:
        return (self.d.get("dev_status") or {}).get(issue["key"])

    def epic_of(self, fields: dict) -> str | None:
        return fields.get(self.epic_field) or (fields.get("parent") or {}).get("key")


# ---------------------------------------------------------------- 規則

def desc_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def fulfil_links(fields: dict, link_name: str) -> list[str]:
    """回傳用 link_name（例如 is fulfilled by）連到的 ticket；兩個方向都算。"""
    out = []
    for lk in fields.get("issuelinks") or []:
        t = lk.get("type") or {}
        if link_name not in (t.get("inward"), t.get("outward"), t.get("name")):
            continue
        other = lk.get("outwardIssue") or lk.get("inwardIssue")
        if other:
            out.append(other["key"])
    return out


def urls_in(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def match_any(url: str, patterns: list[str]) -> bool:
    low = url.lower()
    return any(p.lower() in low for p in patterns)


def days_between(a: str | None, today: dt.date) -> int | None:
    if not a:
        return None
    return (today - dt.date.fromisoformat(a[:10])).days


def base_row(issue: dict, jira_base: str) -> dict:
    f = issue["fields"]
    status = f.get("status") or {}
    return {
        "key": issue["key"],
        "summary": f.get("summary", ""),
        "status": status.get("name", ""),
        "url": f"{jira_base.rstrip('/')}/browse/{issue['key']}" if jira_base else None,
    }


def check_text(issue: dict, rules: dict) -> tuple[list[str], str]:
    f = issue["fields"]
    text = (f.get("description") or "").strip()
    flags = []
    n = len(text)
    if n == 0:
        flags.append("沒有描述")
    elif n < int(rules.get("min_description_chars", 0)):
        flags.append(f"描述太短（{n} 字）")
    if rules.get("require_duedate") and not f.get("duedate"):
        flags.append("沒填期限（due date）")
    return flags, text


def check_request(issue: dict, rules: dict, link_name: str, team_project: str | None,
                  today: dt.date, jira_base: str) -> dict:
    row = base_row(issue, jira_base)
    flags, text = check_text(issue, rules)
    epics = [k for k in fulfil_links(issue["fields"], link_name)
             if not team_project or k.startswith(team_project + "-")]
    if row["status"] in (rules.get("confirmed_statuses") or []) and not epics:
        flags.append(f"已確認（{row['status']}）但還沒有 epic")
    row.update({"flags": flags, "epics": epics, "description": text,
                "age_days": days_between(issue["fields"].get("created"), today)})
    return row


def check_epic(issue: dict, rules: dict, link_name: str, request_project: str | None,
               stories: int, jira_base: str) -> dict:
    row = base_row(issue, jira_base)
    flags, text = check_text(issue, rules)
    f = issue["fields"]
    requests = [k for k in fulfil_links(f, link_name)
                if not request_project or k.startswith(request_project + "-")]
    if rules.get("require_request_link") and not requests:
        flags.append(f"沒有連回 request（{link_name}）")
    category = ((f.get("status") or {}).get("statusCategory") or {}).get("key")
    if rules.get("require_stories_when_in_progress") and category == "indeterminate" and stories == 0:
        flags.append("進行中，但底下沒有 story")
    row.update({"flags": flags, "requests": requests, "stories": stories, "description": text})
    return row


def check_done_story(issue: dict, rules: dict, remote_links: list[dict], dev_prs: int | None,
                     epic: str | None, jira_base: str) -> dict:
    row = base_row(issue, jira_base)
    f = issue["fields"]
    texts = [f.get("description") or ""]
    texts += [c.get("body") or "" for c in ((f.get("comment") or {}).get("comments") or [])]
    urls = [u for t in texts for u in urls_in(t)]
    urls += [((r.get("object") or {}).get("url") or "") for r in remote_links]
    pr = sorted({u for u in urls if match_any(u, rules.get("pr_url_patterns") or [])})
    doc = sorted({u for u in urls if match_any(u, rules.get("doc_url_patterns") or [])} - set(pr))
    attachments = len(f.get("attachment") or [])
    exempt = bool(set(f.get("labels") or []) & set(rules.get("exempt_labels") or []))
    has_pr = bool(pr) or bool(dev_prs)
    has_doc = bool(doc) or (rules.get("attachments_count_as_doc", True) and attachments > 0)
    flags = [] if (exempt or has_pr or has_doc) else ["沒有留 PR 或文件"]
    row.update({
        "flags": flags, "epic": epic, "exempt": exempt,
        "resolved": (f.get("resolutiondate") or "")[:10] or None,
        "evidence": {"pr_links": pr, "doc_links": doc, "dev_status_prs": dev_prs, "attachments": attachments},
    })
    return row


# ---------------------------------------------------------------- collect／report

def checks_dir(data_dir: Path) -> Path:
    return data_dir / "checks"


def load_cache(data_dir: Path) -> dict:
    path = checks_dir(data_dir) / "reviewed.json"
    if not path.exists():
        return {"reviews": {}, "last_collect": None}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_cache(data_dir: Path, cache: dict) -> None:
    path = checks_dir(data_dir) / "reviewed.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def parse_since(text: str | None, today: dt.date, last: str | None) -> dt.date:
    if not text:
        return dt.date.fromisoformat(last) if last else today - dt.timedelta(days=7)
    m = re.fullmatch(r"(\d+)d", text)
    if m:
        return today - dt.timedelta(days=int(m.group(1)))
    return dt.date.fromisoformat(text)


def collect(source: Any, config: dict, cache: dict, since: dt.date, today: dt.date) -> dict:
    jcfg = config.get("jira") or {}
    rules = config["ticket_check"]
    link = jcfg.get("request_epic_link") or "is fulfilled by"
    base = (config.get("report") or {}).get("jira_base_url") or ""
    reviews = cache.get("reviews") or {}

    def needs_review(row: dict) -> bool:
        prev = reviews.get(row["key"])
        return not prev or prev.get("hash") != desc_hash(row["description"])

    requests = [check_request(i, rules["request"], link, jcfg.get("team_project"), today, base)
                for i in source.open_requests()]
    epics = [check_epic(i, rules["epic"], link, jcfg.get("request_project"),
                        source.story_count(i["key"]), base)
             for i in source.open_epics()]
    for row in requests + epics:
        row["hash"] = desc_hash(row["description"])
        row["needs_review"] = bool(row["description"]) and needs_review(row)
        if not row["needs_review"]:
            row["description"] = ""  # 不需要判讀就不帶全文
        else:
            row["description"] = row["description"][:DESC_LIMIT]

    stories = []
    for i in source.done_stories(since):
        stories.append(check_done_story(i, rules["story_done"], source.remote_links(i["key"]),
                                        source.dev_status_prs(i), source.epic_of(i["fields"]), base))
    return {
        "date": today.isoformat(),
        "since": since.isoformat(),
        "checklists": {"request": rules["request"].get("checklist") or [],
                       "epic": rules["epic"].get("checklist") or []},
        "requests": requests,
        "epics": epics,
        "done_stories": stories,
    }


def apply_reviews(found: dict, review: list[dict], cache: dict) -> dict:
    """把 AI 判讀結果併進 cache，並回傳每張 ticket 目前的判讀。"""
    reviews = cache.setdefault("reviews", {})
    by_key = {r["key"]: r for r in review or []}
    for row in found["requests"] + found["epics"]:
        r = by_key.get(row["key"])
        if r is not None:
            reviews[row["key"]] = {"hash": row["hash"], "clear": bool(r.get("clear")),
                                   "missing": list(r.get("missing") or []), "reviewed_on": found["date"]}
        prev = reviews.get(row["key"])
        if prev and prev.get("hash") == row["hash"]:
            row["clear"] = prev["clear"]
            row["missing"] = prev["missing"]
        elif not row.get("description") and not row["needs_review"] and not prev:
            row["clear"], row["missing"] = False, []  # 沒有描述：規則已標記
        else:
            row["clear"], row["missing"] = None, []   # 還沒判讀
    return found


def render_markdown(found: dict) -> str:
    def todo(row: dict) -> list[str]:
        items = list(row["flags"])
        if row.get("clear") is False:
            items += [m for m in row.get("missing") or [] if m not in items]
        if row.get("clear") is None and row.get("needs_review"):
            items.append("（AI 尚未判讀）")
        return items

    def link(row: dict) -> str:
        return f"[{row['key']}]({row['url']})" if row.get("url") else row["key"]

    req = [r for r in found["requests"] if todo(r)]
    epi = [r for r in found["epics"] if todo(r)]
    sto = [r for r in found["done_stories"] if r["flags"]]
    lines = [
        f"# Ticket 檢查（{found['date']}）",
        "",
        f"> 完成的 story 檢查範圍：{found['since']} 之後完成的。Request 與 epic 檢查所有未完成的。",
        "",
        "| 項目 | 要補 | 檢查數 |",
        "|------|------|--------|",
        f"| Request 沒寫清楚 | {len(req)} | {len(found['requests'])} |",
        f"| Epic 沒寫清楚 | {len(epi)} | {len(found['epics'])} |",
        f"| 完成前沒留 PR／文件的 story | {len(sto)} | {len(found['done_stories'])} |",
        "",
    ]
    if req:
        lines += ["## Request 沒寫清楚", "", "| Request | 標題 | 狀態 | 已放 | 要補的地方 |",
                  "|---------|------|------|------|------------|"]
        for r in req:
            age = f"{r['age_days']} 天" if r.get("age_days") is not None else "—"
            lines.append(f"| {link(r)} | {r['summary']} | {r['status']} | {age} | {'；'.join(todo(r))} |")
        lines.append("")
    if epi:
        lines += ["## Epic 沒寫清楚", "", "| Epic | 標題 | 狀態 | Story 數 | 要補的地方 |",
                  "|------|------|------|----------|------------|"]
        for r in epi:
            lines.append(f"| {link(r)} | {r['summary']} | {r['status']} | {r['stories']} | {'；'.join(todo(r))} |")
        lines.append("")
    if sto:
        lines += ["## 完成前沒留 PR 或文件的 story", "",
                  "| Story | 標題 | 完成日 | Epic |", "|-------|------|--------|------|"]
        for r in sto:
            lines.append(f"| {link(r)} | {r['summary']} | {r['resolved'] or '—'} | {r['epic'] or '（沒掛 epic）'} |")
        lines += ["", "> 不需要 PR 的 story（會議、調查）可以加上 exempt label（見 config.yaml 的 ticket_check.story_done.exempt_labels）。", ""]
    if not (req or epi or sto):
        lines += ["全部都沒問題。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ticket 檢查")
    parser.add_argument("cmd", choices=["collect", "report"])
    parser.add_argument("--since", help="完成的 story 從哪天起算：1d、7d 或 YYYY-MM-DD（預設：上次檢查日）")
    parser.add_argument("--date", help="report 用：要合併哪天的 collect 結果（預設今天）")
    parser.add_argument("--fixture", help="用 JSON 檔代替 Jira（測試、demo 用）")
    parser.add_argument("--data-dir")
    parser.add_argument("--today")
    args = parser.parse_args(argv)

    config = pm.load_config()
    data_dir = Path(args.data_dir) if args.data_dir else ROOT / config.get("data_dir", "data")
    today = pm.to_date(args.today) or dt.date.today()
    cache = load_cache(data_dir)
    raw_dir = checks_dir(data_dir) / "raw"

    if args.cmd == "collect":
        since = parse_since(args.since, today, cache.get("last_collect"))
        client = None
        try:
            if args.fixture:
                source: Any = FixtureSource(Path(args.fixture))
            else:
                import jira_client
                profile = jira_client.load_profile()
                client = jira_client.connect(profile)
                source = JiraSource(client, profile, config)
            found = collect(source, config, cache, since, today)
        except Exception as e:  # noqa: BLE001
            print(f"❌ {e}", file=sys.stderr)
            return 1
        finally:
            if client:
                client.close()
        raw_dir.mkdir(parents=True, exist_ok=True)
        out = raw_dir / f"{today.isoformat()}.json"
        out.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        cache["last_collect"] = today.isoformat()
        save_cache(data_dir, cache)
        pending = [r["key"] for r in found["requests"] + found["epics"] if r["needs_review"]]
        print(f"已檢查：request {len(found['requests'])}、epic {len(found['epics'])}、"
              f"{found['since']} 後完成的 story {len(found['done_stories'])}")
        print(f"結果：{out}")
        print(f"需要 AI 判讀描述的：{', '.join(pending) if pending else '無'}")
        return 0

    day = args.date or today.isoformat()
    raw = raw_dir / f"{day}.json"
    if not raw.exists():
        print(f"❌ 找不到 {raw}，請先執行 collect", file=sys.stderr)
        return 1
    with open(raw, encoding="utf-8") as f:
        found = json.load(f)
    review_path = checks_dir(data_dir) / f"{day}-review.yaml"
    review = pm.load_yaml(review_path) if review_path.exists() else []
    if isinstance(review, dict):
        review = review.get("reviews") or []
    found = apply_reviews(found, review, cache)
    save_cache(data_dir, cache)
    md = checks_dir(data_dir) / f"{day}.md"
    md.write_text(render_markdown(found), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
