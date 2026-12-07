#!/usr/bin/env python3
"""週報：從 Jira 快照計算指標，搭配 AI 撰寫的敘述，產生單一檔案的互動式 HTML。

數字由這支程式計算；AI 只寫敘述（narratives/<報表 ID>.yaml）。
報表只呈現團隊層級的數據，不含個人資料。

用法（在 repo 根目錄執行）：
    python scripts/report.py metrics --week 2026-W49     # 輸出指標 JSON，給 AI 寫敘述
    python scripts/report.py render  --week 2026-W49     # 產生 HTML
共用參數：--span 2（雙週報）、--data-dir DIR、--snapshot FILE、--today YYYY-MM-DD
不給 --week 時，預設為上一個完整的週。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pm  # noqa: E402

ROOT = pm.ROOT
TEMPLATES = ROOT / "templates"
COMMIT_RE = re.compile(r"^C-\d+$")
SNAPSHOT_SCHEMA_VERSION = 1


# ---------------------------------------------------------------- 時間

def parse_ts(value: str | None) -> dt.datetime | None:
    """解析 ISO 8601 時間；容許 Jira 常見的 +0800、Z 與毫秒寫法，時區一律去掉。"""
    if not value:
        return None
    text = str(value).strip()
    text = re.sub(r"Z$", "+00:00", text)
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)
    text = re.sub(r"(\.\d+)(?=[+-]\d{2}:\d{2}$|$)", "", text)
    if len(text) == 10:
        text += "T00:00"
    return dt.datetime.fromisoformat(text).replace(tzinfo=None)


def parse_week(text: str) -> dt.date:
    m = re.fullmatch(r"(\d{4})-W(\d{1,2})", text)
    if not m:
        raise ValueError(f"週次格式應為 YYYY-Www，例如 2026-W49：{text!r}")
    return dt.date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)


def week_id(monday: dt.date) -> str:
    year, week, _ = monday.isocalendar()
    return f"{year}-W{week:02d}"


def last_full_week(today: dt.date) -> dt.date:
    return today - dt.timedelta(days=today.weekday() + 7)


def report_id(last_monday: dt.date, span: int) -> str:
    if span == 1:
        return week_id(last_monday)
    first = last_monday - dt.timedelta(weeks=span - 1)
    return f"{week_id(first)}_{week_id(last_monday).split('-')[1]}"


# ---------------------------------------------------------------- 統計

def percentile(values: list[float], p: float) -> float | None:
    """nearest-rank 百分位數。"""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def round1(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


# ---------------------------------------------------------------- 快照

def load_snapshot(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        snap = json.load(f)
    if snap.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
        raise ValueError(f"{path}：schema_version 應為 {SNAPSHOT_SCHEMA_VERSION}")
    return snap


def find_snapshot(data_dir: Path) -> Path:
    files = sorted((data_dir / "snapshots").glob("*.json"))
    if not files:
        raise FileNotFoundError(f"{data_dir / 'snapshots'} 裡沒有快照（*.json）")
    return files[-1]


def normalize(issue: dict, unplanned_labels: set[str], jira_base: str,
              epic_to_commitment: dict[str, str] | None = None) -> dict:
    """把快照的一張 ticket 轉成計算用的格式。

    對應承諾的順序：epic 本身或所屬 epic 在承諾清單的 jira_epic → C-NNN label（備案）。
    """
    epic_to_commitment = epic_to_commitment or {}
    labels = issue.get("labels") or []
    started = parse_ts(issue.get("started"))
    resolved = parse_ts(issue.get("resolved"))
    cycle = None
    if started and resolved:
        cycle = max((resolved - started).total_seconds() / 86400, 0.0)
    key = issue["key"]
    is_epic = str(issue.get("type", "")).lower() == "epic"
    epic = None if is_epic else issue.get("epic")
    commitment = epic_to_commitment.get(key if is_epic else (epic or ""))
    if commitment is None:
        commitment = next((lb for lb in labels if COMMIT_RE.match(lb)), None)
    return {
        "key": key,
        "project": issue.get("project") or key.rsplit("-", 1)[0],
        "summary": issue.get("summary", ""),
        "type": issue.get("type", ""),
        "is_epic": is_epic,
        "epic": epic,
        "links": issue.get("links") or [],
        "status": issue.get("status", ""),
        "category": issue.get("status_category", ""),
        "commitment": commitment,
        # 計畫外：沒掛 epic、也沒對應到承諾，或帶 unplanned label
        "unplanned": any(lb in unplanned_labels for lb in labels) or (not is_epic and not epic and not commitment),
        "created": parse_ts(issue.get("created")),
        "started": started,
        "resolved": resolved,
        "cycle_days": cycle,
        "url": f"{jira_base.rstrip('/')}/browse/{key}" if jira_base else None,
    }


# ---------------------------------------------------------------- 指標

def period_stats(issues: list[dict], start: dt.datetime, end: dt.datetime, aging_days: int) -> dict:
    completed = [i for i in issues if i["resolved"] and start <= i["resolved"] < end]
    created = [i for i in issues if i["created"] and start <= i["created"] < end]
    wip = [i for i in issues
           if i["started"] and i["started"] < end and not (i["resolved"] and i["resolved"] < end)]
    cycles = [i["cycle_days"] for i in completed if i["cycle_days"] is not None]
    stuck = [i for i in wip if (end - i["started"]).days > aging_days]
    return {
        "completed": completed,
        "created": created,
        "wip": wip,
        "stuck": stuck,
        "cycle_p50": round1(percentile(cycles, 50)),
        "cycle_p85": round1(percentile(cycles, 85)),
        "unplanned_completed": [i for i in completed if i["unplanned"]],
    }


def ticket_row(i: dict, titles: dict[str, str], end: dt.datetime | None = None) -> dict:
    row = {
        "key": i["key"], "summary": i["summary"], "type": i["type"], "url": i["url"], "epic": i["epic"],
        "commitment": i["commitment"], "commitment_title": titles.get(i["commitment"] or "", ""),
        "unplanned": i["unplanned"], "cycle_days": round1(i["cycle_days"]),
        "resolved": i["resolved"].date().isoformat() if i["resolved"] else None,
    }
    if end and i["started"]:
        row["age_days"] = (end - i["started"]).days
    return row


def parse_decisions(path: Path, start: dt.date, end: dt.date) -> list[dict]:
    """讀 decisions.md 表格中，日期落在報表期間的列。"""
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        try:
            day = dt.date.fromisoformat(cells[1])
        except ValueError:
            continue
        if start <= day < end:
            rows.append({"id": cells[0], "date": cells[1], "topic": cells[2], "decision": cells[3],
                         "tradeoff": cells[4], "decided_by": cells[5], "brief": cells[6]})
    return rows


def compute(snapshot: dict, items: list[dict], team: dict, config: dict, data_dir: Path,
            last_monday: dt.date, span: int) -> dict:
    rcfg = config["report"]
    planning = config["planning"]
    unplanned = set(rcfg.get("unplanned_labels") or [])
    aging = int(rcfg.get("aging_days", 10))
    history_weeks = int(rcfg.get("history_weeks", 12))
    jcfg = config.get("jira") or {}
    team_project = jcfg.get("team_project")
    request_project = jcfg.get("request_project")
    epic_to_commitment = {str(it["jira_epic"]): it["id"] for it in items if it.get("jira_epic")}
    request_to_commitment = {str(it["jira_request"]): it["id"] for it in items if it.get("jira_request")}
    all_issues = [normalize(i, unplanned, rcfg.get("jira_base_url") or "", epic_to_commitment)
                  for i in snapshot["issues"]]
    in_team = [i for i in all_issues if not team_project or i["project"] == team_project]
    issues = [i for i in in_team if not i["is_epic"]]          # 團隊的工作：story、task、bug
    epics = {i["key"]: i for i in in_team if i["is_epic"]}
    requests = [i for i in all_issues if request_project and i["project"] == request_project]

    first_monday = last_monday - dt.timedelta(weeks=span - 1)
    start = dt.datetime.combine(first_monday, dt.time())
    end = dt.datetime.combine(last_monday + dt.timedelta(weeks=1), dt.time())
    prev_start = start - dt.timedelta(weeks=span)
    cur = period_stats(issues, start, end, aging)
    prev = period_stats(issues, prev_start, start, aging)
    titles = {it["id"]: it.get("title", "") for it in items}

    # 近 N 週趨勢
    history = []
    for w in range(history_weeks - 1, -1, -1):
        ws = end - dt.timedelta(weeks=w + 1)
        we = ws + dt.timedelta(weeks=1)
        s = period_stats(issues, ws, we, aging)
        history.append({"week": week_id(ws.date()), "start": ws.date().isoformat(),
                        "completed": len(s["completed"]), "created": len(s["created"])})
    hist_start = end - dt.timedelta(weeks=history_weeks)
    scatter_src = [i for i in issues
                   if i["resolved"] and hist_start <= i["resolved"] < end and i["cycle_days"] is not None]
    hist_cycles = [i["cycle_days"] for i in scatter_src]
    scatter = [{"key": i["key"], "summary": i["summary"], "resolved": i["resolved"].isoformat(),
                "cycle_days": round1(i["cycle_days"]), "commitment": i["commitment"]}
               for i in scatter_src]

    # 承諾進度：Jira ticket 進度＋排程模擬
    today = min(end.date(), parse_ts(snapshot["fetched_at"]).date())
    plan_rows = {r["id"]: r for r in pm.plan(items, team, planning, today)}
    found = pm.radar(list(plan_rows.values()), today, config["radar"])
    commitments = []
    for it in items:
        cid = it["id"]
        tickets = [i for i in issues if i["commitment"] == cid]
        done_now = [i for i in tickets if i["resolved"] and i["resolved"] < end]
        in_period = [i for i in cur["completed"] if i["commitment"] == cid]
        if it.get("status") in ("dropped",) or (it.get("status") == "done" and not in_period):
            continue
        r = plan_rows.get(cid, {})
        commitments.append({
            "id": cid, "title": it.get("title", ""), "item_status": it.get("status"),
            "deadline": pm.fmt(pm.to_date(it.get("deadline"))) if it.get("deadline") else None,
            "deadline_type": it.get("deadline_type"),
            "finish_expected": pm.fmt(r.get("finish_expected")) if r else None,
            "finish_pessimistic": pm.fmt(r.get("finish_pessimistic")) if r else None,
            "status": r.get("status", "done" if it.get("status") == "done" else "no_deadline"),
            "tickets_total": len([i for i in tickets if i["created"] and i["created"] < end]),
            "tickets_done": len(done_now),
            "done_in_period": len(in_period),
        })
    # Jira 上有在動、但承諾清單沒有的 epic
    epic_keys = set(epics) | {i["epic"] for i in issues if i["epic"]}
    unmapped_epics = []
    for key in sorted(epic_keys - set(epic_to_commitment)):
        stories = [i for i in issues if i["epic"] == key]
        epic = epics.get(key)
        open_ = [i for i in stories if not (i["resolved"] and i["resolved"] < end)]
        done_in_period = [i for i in cur["completed"] if i["epic"] == key]
        if (epic and epic["category"] == "done") and not done_in_period:
            continue
        if not open_ and not done_in_period:
            continue
        unmapped_epics.append({"key": key, "summary": epic["summary"] if epic else "",
                               "url": (epic or {}).get("url"), "open": len(open_),
                               "done_in_period": len(done_in_period)})

    # PM 開了 request、但還沒有承諾也還沒有 epic 的
    epic_link_targets = {lk for e in epics.values() for lk in e["links"]}
    untriaged = []
    for r in requests:
        if r["category"] == "done" or (r["created"] and r["created"] >= end):
            continue
        if r["key"] in request_to_commitment or r["key"] in epic_link_targets:
            continue
        if any(lk in epics or lk in epic_to_commitment for lk in r["links"]):
            continue
        untriaged.append({"key": r["key"], "summary": r["summary"], "status": r["status"], "url": r["url"],
                          "created": r["created"].date().isoformat() if r["created"] else None,
                          "age_days": (end - r["created"]).days if r["created"] else None})
    untriaged.sort(key=lambda x: -(x["age_days"] or 0))

    def count_delta(key: str) -> dict:
        return {"value": len(cur[key]), "previous": len(prev[key])}

    return {
        "report_id": report_id(last_monday, span),
        "product_name": rcfg.get("product_name", ""),
        "span_weeks": span,
        "period": {"start": start.date().isoformat(),
                   "end": (end - dt.timedelta(days=1)).date().isoformat()},
        "snapshot": {"fetched_at": snapshot["fetched_at"], "source": snapshot.get("source", ""),
                     "issues": len(issues)},
        "settings": {"aging_days": aging, "history_weeks": history_weeks},
        "tiles": {
            "completed": count_delta("completed"),
            "created": count_delta("created"),
            "wip": count_delta("wip"),
            "stuck": count_delta("stuck"),
            "cycle_p50": {"value": cur["cycle_p50"], "previous": prev["cycle_p50"]},
            "unplanned": count_delta("unplanned_completed"),
        },
        "completed": [ticket_row(i, titles) for i in sorted(cur["completed"], key=lambda i: i["resolved"])],
        "stuck": [ticket_row(i, titles, end) for i in sorted(cur["stuck"], key=lambda i: i["started"])],
        "commitments": commitments,
        "unmapped_epics": unmapped_epics,
        "untriaged_requests": untriaged,
        "jira_projects": {"team": team_project, "request": request_project},
        "history": history,
        "cycle_scatter": scatter,
        "cycle_reference": {"p50": round1(percentile(hist_cycles, 50)),
                            "p85": round1(percentile(hist_cycles, 85))},
        "decisions_made": parse_decisions(data_dir / "decisions.md", start.date(), end.date()),
        "decisions_pending": [{"id": r["id"], "title": r["title"], "needs": r["needs_decision"],
                               "by": pm.fmt(r["start"])} for r in found["decisions"]],
    }


# ---------------------------------------------------------------- 輸出

STATUS_VIEW = {
    "ok": ("good", "✓", "正常"),
    "at_risk": ("warning", "!", "有風險"),
    "late": ("critical", "✕", "會延誤"),
    "unscheduled": ("serious", "⏸", "排不進"),
    "no_deadline": ("neutral", "–", "無期限"),
    "done": ("good", "✓", "已完成"),
}


def load_narrative(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def render(metrics: dict, narrative: dict) -> str:
    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True)
    data_json = json.dumps(metrics, ensure_ascii=False).replace("<", "\\u003c")
    return env.get_template("weekly.html.j2").render(
        m=metrics, n=narrative, status_view=STATUS_VIEW, data_json=data_json,
        css=(TEMPLATES / "report.css").read_text(encoding="utf-8"),
        js=(TEMPLATES / "report.js").read_text(encoding="utf-8"),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="週報")
    parser.add_argument("cmd", choices=["metrics", "render"])
    parser.add_argument("--week", help="報表最後一週，例如 2026-W49（預設：上一個完整的週）")
    parser.add_argument("--span", type=int, default=1, help="涵蓋幾週（雙週報用 2）")
    parser.add_argument("--data-dir")
    parser.add_argument("--snapshot", help="Jira 快照檔（預設：<data-dir>/snapshots 中最新的）")
    parser.add_argument("--today")
    parser.add_argument("--out", help="HTML 輸出路徑（預設：<data-dir>/reports/weekly-<ID>.html）")
    args = parser.parse_args(argv)

    config, _, _ = pm.load_all(ROOT / "data")
    data_dir = Path(args.data_dir) if args.data_dir else ROOT / config.get("data_dir", "data")
    _, items, team = pm.load_all(data_dir)
    errors, _ = pm.validate(items, team, config)
    if errors:
        print("承諾清單有錯誤，請先執行 python scripts/pm.py validate", file=sys.stderr)
        return 1
    try:
        today = pm.to_date(args.today) or dt.date.today()
        last_monday = parse_week(args.week) if args.week else last_full_week(today)
        snapshot_path = Path(args.snapshot) if args.snapshot else find_snapshot(data_dir)
        snapshot = load_snapshot(snapshot_path)
    except (FileNotFoundError, ValueError) as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1

    metrics = compute(snapshot, items, team, config, data_dir, last_monday, max(args.span, 1))
    if args.cmd == "metrics":
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        return 0

    narrative_path = data_dir / "narratives" / f"{metrics['report_id']}.yaml"
    narrative = load_narrative(narrative_path)
    if not narrative:
        print(f"⚠️  找不到敘述 {narrative_path}，報表的文字區塊會是空的", file=sys.stderr)
    out = Path(args.out) if args.out else data_dir / "reports" / f"weekly-{metrics['report_id']}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(metrics, narrative), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
