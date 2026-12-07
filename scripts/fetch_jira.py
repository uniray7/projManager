#!/usr/bin/env python3
"""從 Jira 抓資料，輸出週報用的快照（data/snapshots/<YYYY-Www>.json，格式見 AGENTS.md）。

    python scripts/fetch_jira.py                 # 抓 BDPBase 的 epic、story 與 BDPPM 的 request
    python scripts/fetch_jira.py --days 120      # 已完成的 ticket 往回抓幾天（預設依 history_weeks）

只讀。依 jira/profile.yaml 決定連線方式、Epic Link 欄位、started／resolved 從哪裡取。
不輸出 assignee 與 ticket 描述。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pm  # noqa: E402
import report  # noqa: E402
from ticket_check import fulfil_links  # noqa: E402

CATEGORY = {"new": "todo", "indeterminate": "in_progress", "done": "done"}


def status_categories(client: Any) -> dict[str, str]:
    """狀態 ID → todo／in_progress／done。"""
    out = {}
    for s in client.get("/rest/api/2/status") or []:
        key = (s.get("statusCategory") or {}).get("key")
        if key in CATEGORY:
            out[str(s.get("id"))] = CATEGORY[key]
    return out


def transitions(issue: dict, cats: dict[str, str]) -> list[tuple[str, str]]:
    """依時間排序的狀態變更：(時間, 變更後的 category)。"""
    out = []
    for h in (issue.get("changelog") or {}).get("histories") or []:
        for item in h.get("items") or []:
            if item.get("field") == "status" and str(item.get("to")) in cats:
                out.append((h.get("created") or "", cats[str(item.get("to"))]))
    return sorted(out)


def to_snapshot_issue(issue: dict, ctx: dict) -> dict:
    f = issue["fields"]
    key = issue["key"]
    project = key.rsplit("-", 1)[0]
    type_name = (f.get("issuetype") or {}).get("name", "")
    is_epic = type_name in ctx["epic_type_names"]
    category = CATEGORY.get(((f.get("status") or {}).get("statusCategory") or {}).get("key"), "todo")
    moves = transitions(issue, ctx["cats"])

    started = None
    if ctx["started_source"] == "changelog":
        # 直接從 todo 拉到 done 的拿不到開始時間，留 null，不計 cycle time
        started = next((t for t, c in moves if c == "in_progress"), None)

    resolved = None
    if category == "done":
        if ctx["resolved_source"] == "changelog":
            resolved = next((t for t, c in reversed(moves) if c == "done"), None)
        else:
            resolved = f.get("resolutiondate")

    epic = None
    if not is_epic and project == ctx["team_project"]:
        epic = f.get(ctx["epic_field"]) if ctx["epic_field"] != "parent" else None
        epic = epic or (f.get("parent") or {}).get("key")

    links: list[str] = []
    if project == ctx["request_project"]:
        links = [k for k in fulfil_links(f, ctx["link"]) if k.startswith(ctx["team_project"] + "-")]
    elif is_epic:
        links = [k for k in fulfil_links(f, ctx["link"]) if k.startswith(ctx["request_project"] + "-")]

    return {
        "key": key,
        "project": project,
        "summary": f.get("summary", ""),
        "type": "Epic" if is_epic else type_name,
        "status": (f.get("status") or {}).get("name", ""),
        "status_category": category,
        "epic": str(epic) if epic else None,
        "links": sorted(set(links)),
        "labels": list(f.get("labels") or []),
        "created": f.get("created"),
        "started": started,
        "resolved": resolved,
    }


def fetch(client: Any, profile: dict, config: dict, days: int, now: dt.datetime) -> dict:
    jcfg = config.get("jira") or {}
    link_cfg = profile.get("story_epic_link") or {}
    ctx = {
        "team_project": jcfg["team_project"],
        "request_project": jcfg["request_project"],
        "link": jcfg.get("request_epic_link") or "is fulfilled by",
        "epic_field": link_cfg.get("field") or (profile.get("fields") or {}).get("epic_link") or "parent",
        "epic_type_names": set(profile.get("epic_type_names") or ["Epic"]),
        "started_source": profile.get("started_source", "changelog"),
        "resolved_source": profile.get("resolved_source", "resolutiondate"),
        "cats": status_categories(client),
    }
    fields = ["summary", "issuetype", "status", "labels", "created", "resolutiondate", "issuelinks", "parent"]
    if ctx["epic_field"] != "parent":
        fields.append(ctx["epic_field"])
    need_changelog = "changelog" in (ctx["started_source"], ctx["resolved_source"])
    recent = f"(statusCategory != Done OR updated >= -{days}d)"
    issues = []
    for project in (ctx["team_project"], ctx["request_project"]):
        jql = f'project = "{project}" AND issuetype not in subTaskIssueTypes() AND {recent} ORDER BY created ASC'
        for raw in client.search(jql, fields, expand="changelog" if need_changelog else None):
            issues.append(to_snapshot_issue(raw, ctx))
    return {
        "schema_version": report.SNAPSHOT_SCHEMA_VERSION,
        "source": "jira",
        "fetched_at": now.strftime("%Y-%m-%dT%H:%M"),
        "issues": issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="從 Jira 抓週報用的快照")
    parser.add_argument("--days", type=int, help="已完成的 ticket 往回抓幾天")
    parser.add_argument("--data-dir")
    parser.add_argument("--out")
    args = parser.parse_args(argv)

    config = pm.load_config()
    data_dir = Path(args.data_dir) if args.data_dir else pm.ROOT / config.get("data_dir", "data")
    history_weeks = int((config.get("report") or {}).get("history_weeks", 12))
    days = args.days or (history_weeks + 2) * 7
    now = dt.datetime.now()

    import jira_client
    client = None
    try:
        profile = jira_client.load_profile()
        client = jira_client.connect(profile)
        snap = fetch(client, profile, config, days, now)
    except Exception as e:  # noqa: BLE001
        print(f"❌ {e}", file=sys.stderr)
        return 1
    finally:
        if client:
            client.close()

    out = Path(args.out) if args.out else data_dir / "snapshots" / f"{report.week_id(now.date())}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    by_project: dict[str, int] = {}
    for i in snap["issues"]:
        by_project[i["project"]] = by_project.get(i["project"], 0) + 1
    epics = sum(1 for i in snap["issues"] if i["type"] == "Epic")
    no_started = sum(1 for i in snap["issues"] if i["status_category"] == "done" and not i["started"])
    print(f"✅ {out}")
    print(f"   ticket：{by_project}；其中 epic {epics} 張")
    if no_started:
        print(f"   ⚠️  {no_started} 張已完成的 ticket 拿不到開始時間，不計 cycle time")
    return 0


if __name__ == "__main__":
    sys.exit(main())
