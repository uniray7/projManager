"""產生假的 Jira 快照，給週報 demo 與測試用。

    python examples/demo/make_snapshot.py

輸出 examples/demo/snapshots/2026-W49.json；固定亂數種子，每次結果相同。
格式見 AGENTS.md「Jira 快照格式」。
"""
from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent / "snapshots" / "2026-W49.json"
FETCHED_AT = dt.datetime(2026, 12, 7, 8, 0)
FIRST_WEEK = dt.date(2026, 8, 31)
WEEKS = 14

# 結構跟團隊實際的 Jira 一樣：
#   BDPPM：PM 開的 request
#   BDPBase：每個 request 確認後開一個 epic，epic 底下拆 story
# 每個 epic 的 story 標題來源；None 代表沒掛 epic 的維運、支援工作
TOPICS = {
    "BDPBase-11": ["部門甲 workspace：建立 raw database", "部門甲 workspace：設定 resource group",
              "部門甲 workspace：匯入初始 schema", "部門甲 workspace：連線測試",
              "部門甲 workspace：交付使用說明"],
    "BDPBase-12": ["Service account：申請表單欄位", "Service account：grant／revoke 腳本",
              "Service account：權限上限檢查", "Service account：憑證交付流程",
              "Service account：稽核紀錄"],
    "BDPBase-13": ["驗證 GRANT_PRIV 限制", "驗證 TRUNCATE 權限", "驗證回收站權限",
              "驗證 information_schema 隔離"],
    "BDPBase-19": ["Nomad 1.11.3 release notes 查核", "Nomad 升級演練"],
    "BDPBase-15": ["Kafka topic 自助申請：表單", "Kafka topic 自助申請：審核流程"],
    None: ["處理 FE 記憶體告警", "協助使用者排查慢查詢", "更新監控 dashboard",
           "修正備份腳本錯誤", "回覆申請會議提問", "清理過期測試資料"],
}
# 每週新 ticket 分給哪些承諾（隨時間推移，重心從 C-009 移到 C-001／C-002）
WEIGHTS_EARLY = {"BDPBase-19": 3, "BDPBase-13": 2, "BDPBase-11": 1, None: 2}
WEIGHTS_LATE = {"BDPBase-11": 3, "BDPBase-12": 3, "BDPBase-13": 1, "BDPBase-15": 1, None: 2}
EPICS = {  # epic：標題、狀態、連到哪張 request
    "BDPBase-11": ("部門甲開通 workspace", "In Progress", ["BDPPM-31"]),
    "BDPBase-12": ("Service account 申請（平台代操作版）", "In Progress", []),
    "BDPBase-13": ("實機驗證批次一（權限）", "In Progress", []),
    "BDPBase-15": ("Kafka topic 自助申請", "In Progress", ["BDPPM-36"]),
    "BDPBase-19": ("Nomad 升級評估", "Done", []),
}
REQUESTS = [  # PM 開的 request：編號、標題、狀態、建立日、連到哪個 epic
    ("BDPPM-31", "部門甲要開通 OLAP workspace", "In Dev", "2026-10-20T10:00", ["BDPBase-11"]),
    ("BDPPM-35", "提供 Doris 連線範例給部門丁", "Done", "2026-10-05T10:00", []),
    ("BDPPM-36", "Kafka topic 可以自助申請", "In Dev", "2026-10-28T10:00", ["BDPBase-15"]),
    ("BDPPM-38", "部門乙 managed 試點上線", "Confirmed", "2026-11-20T10:00", []),
    ("BDPPM-40", "給高層的平台用量簡報", "Confirmed", "2026-12-01T10:00", []),
    ("BDPPM-42", "部門戊想把 HBase 報表搬到 Doris", "Open", "2026-11-10T14:00", []),
    ("BDPPM-45", "查詢逾時的告警通知改寄群組信箱", "Open", "2026-12-02T09:00", []),
]


def main() -> None:
    rng = random.Random(49)
    issues = []
    n = 100
    for key, (summary, status, links) in EPICS.items():
        cat = "done" if status == "Done" else "in_progress"
        issues.append({
            "key": key, "project": "BDPBase", "summary": summary, "type": "Epic", "status": status,
            "status_category": cat, "labels": [], "epic": None, "links": links,
            "created": "2026-09-01T09:00", "started": "2026-09-02T09:00",
            "resolved": "2026-10-20T09:00" if cat == "done" else None,
        })
    for key, summary, status, created, links in REQUESTS:
        cat = {"Done": "done", "In Dev": "in_progress"}.get(status, "todo")
        issues.append({
            "key": key, "project": "BDPPM", "summary": summary, "type": "Request", "status": status,
            "status_category": cat, "labels": [], "epic": None, "links": links,
            "created": created, "started": None, "resolved": "2026-10-15T09:00" if cat == "done" else None,
        })
    for w in range(WEEKS):
        week = FIRST_WEEK + dt.timedelta(weeks=w)
        weights = WEIGHTS_EARLY if w < 6 else WEIGHTS_LATE
        keys, ws = zip(*weights.items())
        for _ in range(rng.randint(3, 7)):
            n += 1
            epic = rng.choices(keys, ws)[0]
            created = dt.datetime.combine(week, dt.time(9)) + dt.timedelta(
                days=rng.randint(0, 4), hours=rng.randint(0, 8))
            unplanned = False
            started = created + dt.timedelta(days=rng.choice([0, 0, 1, 2, 3, 5]))
            cycle = rng.lognormvariate(1.5, 0.6) + (4 if epic == "BDPBase-12" else 0)
            resolved = started + dt.timedelta(days=cycle)
            if started > FETCHED_AT:
                started = None
            if resolved > FETCHED_AT or started is None:
                resolved = None
            if started and not resolved and rng.random() < 0.25 and w > 9:
                started = None  # 還在 To Do
            if epic == "BDPBase-19" and resolved is None:  # 這個 epic 已完成
                started = started or created
                resolved = started + dt.timedelta(days=3)
            category = "done" if resolved else ("in_progress" if started else "todo")
            labels = ["unplanned"] if unplanned else []
            issues.append({
                "key": f"BDPBase-{n}",
                "project": "BDPBase",
                "summary": rng.choice(TOPICS[epic]),
                "type": "Bug" if epic is None and rng.random() < 0.4 else "Story",
                "epic": epic,
                "links": [],
                "status": {"todo": "To Do", "in_progress": "In Progress", "done": "Done"}[category],
                "status_category": category,
                "labels": labels,
                "created": created.isoformat(timespec="minutes"),
                "started": started.isoformat(timespec="minutes") if started else None,
                "resolved": resolved.isoformat(timespec="minutes") if resolved else None,
            })
    # 刻意放兩張卡很久的 ticket，讓報表的「卡住」區塊有內容
    for key, summary, epic, started in [
        ("BDPBase-90", "Service account：與 Tool Team 對齊 Admin 後台 API", "BDPBase-12", "2026-11-12T10:00"),
        ("BDPBase-91", "驗證 Arrow Flight SQL 的 DDL 支援範圍", "BDPBase-13", "2026-11-20T14:00"),
    ]:
        issues.append({
            "key": key, "project": "BDPBase", "summary": summary, "type": "Story", "status": "In Progress",
            "status_category": "in_progress", "labels": [], "epic": epic, "links": [],
            "created": started, "started": started, "resolved": None,
        })
    snapshot = {
        "schema_version": 1,
        "source": "demo",
        "fetched_at": FETCHED_AT.isoformat(timespec="minutes"),
        "issues": issues,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"寫入 {OUT}（{len(issues)} 張 ticket）")


if __name__ == "__main__":
    main()
