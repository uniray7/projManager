#!/usr/bin/env python3
"""projManager CLI：驗證資料、排程模擬、雷達、急件影響評估。

日期與工作量一律由這支程式計算，AI 只負責解讀與撰寫。
相容 Python 3.10+，只依賴 pyyaml。

用法（在 repo 根目錄執行）：
    python scripts/pm.py validate
    python scripts/pm.py plan [--by-quarter]
    python scripts/pm.py radar
    python scripts/pm.py impact --title "急件" --size M --confidence low --at 1
    python scripts/pm.py next-id
共用參數：--data-dir DIR（預設 config.yaml 的 data_dir）、--today YYYY-MM-DD、--json
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent

ENUMS = {
    "type": {"onboarding", "feature", "verification", "report", "ops", "other"},
    "source": {"manager", "pm", "self"},
    "deadline_type": {"hard", "soft", "none"},
    "confidence": {"high", "medium", "low"},
    "status": {"proposed", "planned", "in_progress", "blocked", "done", "dropped"},
}
ACTIVE = {"proposed", "planned", "in_progress", "blocked"}
JIRA_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*-\d+$")
STATUS_LABEL = {
    "ok": "正常",
    "at_risk": "有風險",
    "late": "會延誤",
    "no_deadline": "無期限",
    "unscheduled": "排不進",
}


# ---------------------------------------------------------------- 讀取資料

def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def to_date(value: Any) -> dt.date | None:
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value))


def load_config() -> dict:
    """讀 config.yaml；report.jira_base_url 沒填時，用 jira/profile.yaml 的 base_url。"""
    config = load_yaml(ROOT / "config.yaml")
    rcfg = config.setdefault("report", {}) or {}
    config["report"] = rcfg
    profile = ROOT / "jira" / "profile.yaml"
    if not rcfg.get("jira_base_url") and profile.exists():
        rcfg["jira_base_url"] = (load_yaml(profile) or {}).get("base_url") or ""
    return config


def load_all(data_dir: Path) -> tuple[dict, list[dict], dict]:
    config = load_config()
    items = load_yaml(data_dir / "commitments.yaml").get("items") or []
    team = load_yaml(data_dir / "team.yaml")
    return config, items, team


# ---------------------------------------------------------------- 驗證

def validate(items: list[dict], team: dict, config: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    sizes = set(config["planning"]["size_effort_weeks"])
    ids = [it.get("id") for it in items]
    seen: set[str] = set()
    if sum(float(m.get("capacity", 0) or 0) for m in (team.get("members") or [])) <= 0:
        warnings.append("team.yaml 沒有成員或產能總和為 0，所有項目都會排不進")
    for i, it in enumerate(items, 1):
        where = f"#{i} {it.get('id') or '(無 id)'}"
        for key in ("id", "title", "size", "confidence", "status"):
            if not it.get(key):
                errors.append(f"{where}：缺少 {key}")
        if it.get("id") in seen:
            errors.append(f"{where}：id 重複")
        seen.add(it.get("id"))
        if it.get("size") and it["size"] not in sizes:
            errors.append(f"{where}：size 必須是 {sorted(sizes)} 之一")
        for key, allowed in ENUMS.items():
            if it.get(key) and it[key] not in allowed:
                errors.append(f"{where}：{key}={it[key]!r} 不在 {sorted(allowed)}")
        for key in ("deadline", "requested_on", "start_after"):
            try:
                to_date(it.get(key))
            except ValueError:
                errors.append(f"{where}：{key} 不是 YYYY-MM-DD 格式")
        for dep in it.get("depends_on") or []:
            if dep not in ids:
                errors.append(f"{where}：depends_on 指向不存在的 {dep}")
        for key in ("jira_epic", "jira_request"):
            val = it.get(key)
            if val is not None and not JIRA_KEY_RE.match(str(val)):
                errors.append(f"{where}：{key}={val!r} 不是 Jira 編號（例如 BDPBase-123）")
        if it.get("deadline") and not it.get("deadline_type"):
            warnings.append(f"{where}：有 deadline 但沒標 deadline_type（hard／soft）")
        if it.get("status") == "in_progress" and not it.get("owners"):
            warnings.append(f"{where}：進行中但沒有 owner")
        if it.get("status") == "blocked" and not (it.get("blocked_by") or it.get("needs_decision")):
            warnings.append(f"{where}：blocked 但沒寫被什麼擋住（blocked_by）")
    for key in ("jira_epic", "jira_request"):
        vals = [it.get(key) for it in items if it.get(key)]
        for dup in sorted({v for v in vals if vals.count(v) > 1}):
            errors.append(f"{key} {dup} 被多個承諾使用")
    names = [m.get("name") for m in team.get("members") or []]
    if len(names) != len(set(names)):
        errors.append("team.yaml：成員名稱重複")
    for it in items:
        for owner in it.get("owners") or []:
            if owner not in names:
                warnings.append(f"{it.get('id')}：owner {owner!r} 不在 team.yaml")
    return errors, warnings


# ---------------------------------------------------------------- 排程模擬

def week_start_of(day: dt.date) -> dt.date:
    """回傳 day 當週或下一週的週一（週末算下週）。"""
    if day.weekday() >= 5:
        return day + dt.timedelta(days=7 - day.weekday())
    return day - dt.timedelta(days=day.weekday())


def effort_of(it: dict, planning: dict, pessimistic: bool) -> float:
    base = it.get("remaining_weeks")
    if base is None:
        base = planning["size_effort_weeks"][it["size"]]
    if pessimistic:
        base *= planning["confidence_multiplier"][it["confidence"]]
    return float(base)


def people_of(it: dict, planning: dict) -> float:
    return float(it.get("people") or planning["default_people"][it["size"]])


def team_capacity(team: dict, planning: dict) -> float:
    members = team.get("members") or []
    raw = sum(float(m.get("capacity", 1.0)) for m in members)
    return raw * planning["focus_factor"]


def simulate(items: list[dict], capacity: float, planning: dict, start: dt.date,
             pessimistic: bool) -> dict[str, dict]:
    """依清單順序（＝優先順序）把每週產能分給各項目。

    規則：越上面越先拿產能；每個項目每週最多拿 people × focus_factor；
    depends_on 的項目要在前一週以前完成；blocked 的項目與依賴它的項目不排。
    """
    focus = planning["focus_factor"]
    horizon = int(planning.get("horizon_weeks", 104))
    active = [it for it in items if it.get("status") in ACTIVE]
    done_ids = {it["id"] for it in items if it.get("status") == "done"}
    remaining = {it["id"]: effort_of(it, planning, pessimistic) for it in active}
    result = {it["id"]: {"start": None, "finish": None} for it in active}

    blocked = {it["id"] for it in active if it.get("status") == "blocked"}
    changed = True
    while changed:  # 依賴到 blocked／dropped／不存在的項目，也排不進
        changed = False
        for it in active:
            if it["id"] in blocked:
                continue
            for dep in it.get("depends_on") or []:
                if dep in done_ids:
                    continue
                if dep in blocked or dep not in remaining:
                    blocked.add(it["id"])
                    changed = True
                    break

    for w in range(horizon):
        week = start + dt.timedelta(weeks=w)
        cap = capacity
        for it in active:
            iid = it["id"]
            if iid in blocked or result[iid]["finish"] is not None:
                continue
            if cap <= 1e-9:
                break
            start_after = to_date(it.get("start_after"))
            if start_after and start_after > week:
                continue
            deps_ok = all(
                d in done_ids or (result[d]["finish"] is not None and result[d]["finish"] <= week)
                for d in it.get("depends_on") or []
            )
            if not deps_ok:
                continue
            rate = min(cap, people_of(it, planning) * focus)
            if rate <= 1e-9:
                continue
            if result[iid]["start"] is None:
                result[iid]["start"] = week
            give = min(rate, remaining[iid])
            if remaining[iid] - give <= 1e-9:
                days = math.ceil(remaining[iid] / rate * 7)
                result[iid]["finish"] = week + dt.timedelta(days=max(days, 1))
            remaining[iid] -= give
            cap -= give
    return result


def plan(items: list[dict], team: dict, planning: dict, today: dt.date) -> list[dict]:
    """回傳每個進行中／未開始項目的預估：expected 與 pessimistic 兩種。"""
    start = week_start_of(today)
    capacity = team_capacity(team, planning)
    exp = simulate(items, capacity, planning, start, pessimistic=False)
    pes = simulate(items, capacity, planning, start, pessimistic=True)
    rows = []
    rank = 0
    for it in items:
        if it.get("status") not in ACTIVE:
            continue
        rank += 1
        iid = it["id"]
        deadline = to_date(it.get("deadline"))
        e_fin, p_fin = exp[iid]["finish"], pes[iid]["finish"]
        if e_fin is None:
            status = "unscheduled"
        elif deadline is None:
            status = "no_deadline"
        elif e_fin > deadline:
            status = "late"
        elif p_fin is None or p_fin > deadline:
            status = "at_risk"
        else:
            status = "ok"
        latest_start = None
        if deadline:
            weeks = effort_of(it, planning, True) / (people_of(it, planning) * planning["focus_factor"])
            latest_start = deadline - dt.timedelta(days=math.ceil(weeks * 7))
        rows.append({
            "rank": rank,
            "id": iid,
            "title": it.get("title"),
            "size": it.get("size"),
            "confidence": it.get("confidence"),
            "item_status": it.get("status"),
            "owners": it.get("owners") or [],
            "deadline": deadline,
            "deadline_type": it.get("deadline_type"),
            "start": exp[iid]["start"],
            "finish_expected": e_fin,
            "finish_pessimistic": p_fin,
            "latest_start": latest_start,
            "status": status,
            "needs_decision": it.get("needs_decision") or [],
            "blocked_by": it.get("blocked_by") or [],
        })
    return rows


# ---------------------------------------------------------------- 雷達

def radar(rows: list[dict], today: dt.date, radar_cfg: dict) -> dict[str, list[dict]]:
    owner_window = today + dt.timedelta(weeks=radar_cfg["owner_needed_within_weeks"])
    lookahead = today + dt.timedelta(weeks=radar_cfg["lookahead_weeks"])
    out: dict[str, list[dict]] = {
        "late": [], "at_risk": [], "past_latest_start": [], "no_owner": [],
        "decisions": [], "blocked": [], "upcoming_deadlines": [],
    }
    for r in rows:
        if r["status"] in ("late", "at_risk"):
            out[r["status"]].append(r)
        if (r["latest_start"] and r["latest_start"] <= today
                and r["item_status"] not in ("in_progress",)):
            out["past_latest_start"].append(r)
        if r["start"] and r["start"] <= owner_window and not r["owners"]:
            out["no_owner"].append(r)
        if r["needs_decision"] and r["item_status"] != "in_progress":
            out["decisions"].append(r)
        if r["item_status"] == "blocked" or r["status"] == "unscheduled":
            out["blocked"].append(r)
        if r["deadline"] and today <= r["deadline"] <= lookahead:
            out["upcoming_deadlines"].append(r)
    return out


# ---------------------------------------------------------------- 急件影響

def insert_item(items: list[dict], new: dict, at: int | None, before: str | None,
                after: str | None) -> list[dict]:
    """在優先順序中插入新項目。at 是 active 項目中的名次（1 起算）。"""
    scenario = copy.deepcopy(items)
    ids = [it["id"] for it in scenario]
    if before:
        idx = ids.index(before)
    elif after:
        idx = ids.index(after) + 1
    else:
        rank = max(at or 1, 1)
        active_idx = [i for i, it in enumerate(scenario) if it.get("status") in ACTIVE]
        idx = active_idx[rank - 1] if rank <= len(active_idx) else len(scenario)
    scenario.insert(idx, new)
    return scenario


def impact(items: list[dict], team: dict, planning: dict, today: dt.date, new: dict,
           at: int | None, before: str | None, after: str | None) -> dict:
    base_rows = {r["id"]: r for r in plan(items, team, planning, today)}
    scenario = insert_item(items, new, at, before, after)
    new_rows = plan(scenario, team, planning, today)
    shifted = []
    for r in new_rows:
        b = base_rows.get(r["id"])
        if not b:
            continue
        shift = _days(b["finish_expected"], r["finish_expected"])
        if shift:
            shifted.append({
                "id": r["id"], "title": r["title"], "deadline": r["deadline"],
                "deadline_type": r["deadline_type"],
                "finish_before": b["finish_expected"], "finish_after": r["finish_expected"],
                "shift_days": shift,
                "status_before": b["status"], "status_after": r["status"],
            })
    new_row = next(r for r in new_rows if r["id"] == new["id"])
    worsened = [s for s in shifted if _worse(s["status_before"], s["status_after"])]
    return {"new_item": new_row, "shifted": shifted, "worsened": worsened}


def _days(a: dt.date | None, b: dt.date | None) -> int | None:
    if a is None and b is None:
        return 0
    if a is None or b is None:
        return None  # 原本排得進、現在排不進（或相反）
    return (b - a).days


def _worse(before: str, after: str) -> bool:
    order = {"no_deadline": 0, "ok": 0, "at_risk": 1, "late": 2, "unscheduled": 3}
    return order[after] > order[before]


# ---------------------------------------------------------------- 輸出

def fmt(d: dt.date | None) -> str:
    return d.isoformat() if d else "—"


def quarter_of(d: dt.date | None) -> str:
    if d is None:
        return "排不進"
    return f"{d.year} Q{(d.month - 1) // 3 + 1}"


def print_plan(rows: list[dict], capacity: float, by_quarter: bool) -> None:
    print(f"團隊每週有效產能：{capacity:.1f} 人週\n")
    header = "| # | ID | 項目 | 規模 | 信心 | 預計開工 | 預計完成 | 悲觀完成 | Deadline | 狀態 |"
    line = "|---|----|------|------|------|----------|----------|----------|----------|------|"
    groups: dict[str, list[dict]] = {}
    for r in rows:
        key = quarter_of(r["finish_expected"]) if by_quarter else "all"
        groups.setdefault(key, []).append(r)
    for key, group in groups.items():
        if by_quarter:
            print(f"### 預計 {key} 完成\n")
        print(header)
        print(line)
        for r in group:
            dl = fmt(r["deadline"]) + (f"（{r['deadline_type']}）" if r["deadline"] else "")
            print(f"| {r['rank']} | {r['id']} | {r['title']} | {r['size']} | {r['confidence']} "
                  f"| {fmt(r['start'])} | {fmt(r['finish_expected'])} | {fmt(r['finish_pessimistic'])} "
                  f"| {dl} | {STATUS_LABEL[r['status']]} |")
        print()


def print_radar(found: dict[str, list[dict]], today: dt.date) -> None:
    print(f"# Deadline Radar（{today}）\n")
    sections = [
        ("late", "🔴 預計會延誤", lambda r: f"預計 {fmt(r['finish_expected'])} 完成，deadline {fmt(r['deadline'])}（{r['deadline_type']}）"),
        ("at_risk", "🟠 有風險（悲觀估計會超過 deadline）", lambda r: f"預計 {fmt(r['finish_expected'])}，悲觀 {fmt(r['finish_pessimistic'])}，deadline {fmt(r['deadline'])}"),
        ("past_latest_start", "🟠 已過最晚開工日、還沒開始", lambda r: f"最晚開工日 {fmt(r['latest_start'])}，狀態 {r['item_status']}"),
        ("no_owner", "🟡 即將開工但沒有 owner", lambda r: f"預計 {fmt(r['start'])} 開工"),
        ("decisions", "🟡 等待決策", lambda r: f"{', '.join(r['needs_decision'])} 需在 {fmt(r['start'])} 前決定"),
        ("blocked", "⚪ 被擋住／排不進", lambda r: f"blocked_by: {', '.join(r['blocked_by'] + r['needs_decision']) or '依賴項目被擋住'}"),
        ("upcoming_deadlines", "📅 近期 deadline", lambda r: f"{fmt(r['deadline'])}（{r['deadline_type']}），{STATUS_LABEL[r['status']]}"),
    ]
    for key, title, desc in sections:
        rows = found[key]
        print(f"## {title}（{len(rows)}）")
        for r in rows:
            print(f"- {r['id']} {r['title']}：{desc(r)}")
        print()


def print_impact(result: dict) -> None:
    n = result["new_item"]
    print("## 新項目的預估\n")
    print(f"- 預計開工：{fmt(n['start'])}")
    print(f"- 預計完成：{fmt(n['finish_expected'])}（悲觀：{fmt(n['finish_pessimistic'])}）")
    print(f"- 要求期限：{fmt(n['deadline'])} → {STATUS_LABEL[n['status']]}\n")
    print(f"## 受影響的既有項目（{len(result['shifted'])}）\n")
    if not result["shifted"]:
        print("無。\n")
        return
    print("| ID | 項目 | Deadline | 原預計完成 | 新預計完成 | 延後 | 狀態變化 |")
    print("|----|------|----------|------------|------------|------|----------|")
    for s in result["shifted"]:
        shift = "排不進" if s["shift_days"] is None else f"{s['shift_days']} 天"
        dl = fmt(s["deadline"]) + (f"（{s['deadline_type']}）" if s["deadline"] else "")
        print(f"| {s['id']} | {s['title']} | {dl} | {fmt(s['finish_before'])} | {fmt(s['finish_after'])} "
              f"| {shift} | {STATUS_LABEL[s['status_before']]} → {STATUS_LABEL[s['status_after']]} |")
    print()
    if result["worsened"]:
        print("⚠️ 狀態變差的項目：" + "、".join(f"{s['id']} {s['title']}" for s in result["worsened"]))


def to_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2,
                      default=lambda o: o.isoformat() if isinstance(o, dt.date) else str(o))


def next_id(items: list[dict]) -> str:
    nums = [int(str(it["id"]).split("-")[1]) for it in items
            if str(it.get("id", "")).startswith("C-") and str(it["id"]).split("-")[1].isdigit()]
    return f"C-{(max(nums) if nums else 0) + 1:03d}"


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="projManager CLI")
    parser.add_argument("--data-dir", help="資料目錄（預設 config.yaml 的 data_dir）")
    parser.add_argument("--today", help="以這天為今天（YYYY-MM-DD），測試或回溯用")
    parser.add_argument("--json", action="store_true", help="輸出 JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="檢查資料格式")
    p_plan = sub.add_parser("plan", help="依優先順序與產能預估各項目的完成日")
    p_plan.add_argument("--by-quarter", action="store_true", help="依預計完成季度分組")
    sub.add_parser("radar", help="列出延誤、風險、缺 owner、待決策的項目")
    sub.add_parser("next-id", help="下一個可用的 commitment ID")
    p_imp = sub.add_parser("impact", help="模擬插入新項目後，既有項目延後多少")
    p_imp.add_argument("--title", required=True)
    p_imp.add_argument("--size", required=True)
    p_imp.add_argument("--confidence", required=True, choices=sorted(ENUMS["confidence"]))
    p_imp.add_argument("--people", type=float)
    p_imp.add_argument("--deadline")
    p_imp.add_argument("--deadline-type", default="hard", choices=sorted(ENUMS["deadline_type"]))
    p_imp.add_argument("--start-after")
    p_imp.add_argument("--depends-on", nargs="*", default=[])
    pos = p_imp.add_mutually_exclusive_group()
    pos.add_argument("--at", type=int, help="插在第幾名（1 起算，只算未完成項目）；預設 1")
    pos.add_argument("--before", help="插在某個 ID 之前")
    pos.add_argument("--after", help="插在某個 ID 之後")
    args = parser.parse_args(argv)

    config = load_yaml(ROOT / "config.yaml")
    data_dir = Path(args.data_dir) if args.data_dir else ROOT / config.get("data_dir", "data")
    _, items, team = load_all(data_dir)
    planning = config["planning"]
    today = to_date(args.today) or dt.date.today()

    errors, warnings = validate(items, team, config)
    if args.cmd == "validate":
        if args.json:
            print(to_json({"errors": errors, "warnings": warnings}))
        else:
            for e in errors:
                print(f"❌ {e}")
            for w in warnings:
                print(f"⚠️  {w}")
            if not errors and not warnings:
                print("✅ 資料格式正確")
        return 1 if errors else 0
    if errors:
        print("資料有錯誤，請先修正（python scripts/pm.py validate）：", file=sys.stderr)
        for e in errors:
            print(f"  ❌ {e}", file=sys.stderr)
        return 1

    if args.cmd == "next-id":
        print(next_id(items))
        return 0

    if args.cmd == "plan":
        rows = plan(items, team, planning, today)
        if args.json:
            print(to_json({"capacity_per_week": team_capacity(team, planning), "rows": rows}))
        else:
            print_plan(rows, team_capacity(team, planning), args.by_quarter)
        return 0

    if args.cmd == "radar":
        found = radar(plan(items, team, planning, today), today, config["radar"])
        print(to_json(found) if args.json else "", end="")
        if not args.json:
            print_radar(found, today)
        return 0

    if args.cmd == "impact":
        if args.size not in planning["size_effort_weeks"]:
            print(f"size 必須是 {sorted(planning['size_effort_weeks'])} 之一", file=sys.stderr)
            return 1
        new = {
            "id": "NEW", "title": args.title, "size": args.size, "confidence": args.confidence,
            "status": "planned", "deadline": args.deadline, "deadline_type": args.deadline_type,
            "start_after": args.start_after, "depends_on": args.depends_on,
        }
        if args.people:
            new["people"] = args.people
        ids = {it["id"] for it in items}
        for flag, ref in (("--before", args.before), ("--after", args.after), ("--depends-on", args.depends_on)):
            if ref and ref not in ids:
                print(f"{flag} 指定的 {ref} 不在承諾清單裡", file=sys.stderr)
                return 1
        result = impact(items, team, planning, today, new, args.at, args.before, args.after)
        print(to_json(result) if args.json else "", end="")
        if not args.json:
            print_impact(result)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
