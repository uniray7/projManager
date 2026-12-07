"""report.py 的單元測試。執行：python -m unittest discover -s tests"""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import report  # noqa: E402

CONFIG = {
    "planning": {
        "focus_factor": 1.0,
        "size_effort_weeks": {"S": 1, "M": 2, "L": 4, "XL": 8},
        "default_people": {"S": 1, "M": 1, "L": 1, "XL": 1},
        "confidence_multiplier": {"high": 1.0, "medium": 1.5, "low": 2.0},
        "horizon_weeks": 52,
    },
    "radar": {"lookahead_weeks": 8, "owner_needed_within_weeks": 2},
    "report": {"product_name": "測試", "jira_base_url": "https://jira.example.com",
               "history_weeks": 4, "aging_days": 10, "unplanned_labels": ["unplanned"]},
}
TEAM = {"members": [{"name": "A"}]}
W49 = dt.date(2026, 11, 30)  # 2026-W49 的週一


def issue(key, created, started=None, resolved=None, labels=(), summary="工作"):
    cat = "done" if resolved else ("in_progress" if started else "todo")
    return {"key": key, "summary": summary, "type": "Task", "status": cat, "status_category": cat,
            "labels": list(labels), "created": created, "started": started, "resolved": resolved}


def snapshot(*issues):
    return {"schema_version": 1, "source": "test", "fetched_at": "2026-12-07T08:00", "issues": list(issues)}


class TimeTest(unittest.TestCase):
    def test_parse_ts_variants(self):
        expect = dt.datetime(2026, 12, 7, 8, 30)
        for raw in ["2026-12-07T08:30", "2026-12-07T08:30:00.000+0800",
                    "2026-12-07T08:30:00Z", "2026-12-07T08:30:00+08:00"]:
            self.assertEqual(report.parse_ts(raw), expect, raw)
        self.assertEqual(report.parse_ts("2026-12-07"), dt.datetime(2026, 12, 7))
        self.assertIsNone(report.parse_ts(None))

    def test_weeks(self):
        self.assertEqual(report.parse_week("2026-W49"), W49)
        self.assertEqual(report.week_id(W49), "2026-W49")
        self.assertEqual(report.last_full_week(dt.date(2026, 12, 9)), W49)
        self.assertEqual(report.report_id(W49, 2), "2026-W48_W49")

    def test_percentile(self):
        self.assertEqual(report.percentile([1, 2, 3, 4], 50), 2)
        self.assertEqual(report.percentile([1, 2, 3, 4], 85), 4)
        self.assertIsNone(report.percentile([], 50))


class ComputeTest(unittest.TestCase):
    def compute(self, snap, items=(), span=1):
        with tempfile.TemporaryDirectory() as d:
            return report.compute(snap, list(items), TEAM, CONFIG, Path(d), W49, span)

    def test_period_counts(self):
        snap = snapshot(
            issue("A-1", "2026-11-20T09:00", "2026-11-25T09:00", "2026-12-01T09:00", ["C-001"]),
            issue("A-2", "2026-12-01T09:00", "2026-12-02T09:00", "2026-12-04T09:00", ["unplanned"]),
            issue("A-3", "2026-11-10T09:00", "2026-11-12T09:00"),          # 卡住 24 天
            issue("A-4", "2026-12-03T09:00", "2026-12-05T09:00"),          # 進行中、沒卡住
            issue("A-5", "2026-11-24T09:00", "2026-11-25T09:00", "2026-11-26T09:00"),  # 上週完成
            issue("A-6", "2026-12-08T09:00"),                               # 報表期間之後
        )
        m = self.compute(snap, [{"id": "C-001", "title": "承諾一", "size": "M",
                                 "confidence": "high", "status": "in_progress"}])
        self.assertEqual(m["tiles"]["completed"], {"value": 2, "previous": 1})
        self.assertEqual(m["tiles"]["created"]["value"], 2)  # A-2、A-4
        self.assertEqual(m["tiles"]["wip"]["value"], 2)
        self.assertEqual([t["key"] for t in m["stuck"]], ["A-3"])
        self.assertEqual(m["stuck"][0]["age_days"], 24)
        self.assertEqual(m["tiles"]["unplanned"]["value"], 1)
        self.assertEqual(m["completed"][0]["cycle_days"], 6.0)  # 11/25 → 12/1
        self.assertEqual(m["completed"][0]["url"], "https://jira.example.com/browse/A-1")
        c = m["commitments"][0]
        self.assertEqual((c["tickets_done"], c["tickets_total"], c["done_in_period"]), (1, 1, 1))
        self.assertEqual(len(m["history"]), 4)
        self.assertEqual(m["history"][-1]["completed"], 2)

    def test_label_fallback_when_no_epic(self):
        snap = snapshot(issue("A-1", "2026-12-01T09:00", labels=["C-099"]))
        self.assertEqual(self.compute(snap)["unmapped_epics"], [])

    def test_epic_structure(self):
        cfg = dict(CONFIG, jira={"team_project": "BASE", "request_project": "PM"})
        def with_(i, **kw):
            i.update(kw)
            return i
        snap = snapshot(
            with_(issue("BASE-1", "2026-11-01T09:00", "2026-11-02T09:00"), type="Epic", links=["PM-1"]),
            with_(issue("BASE-2", "2026-11-01T09:00", "2026-11-02T09:00"), type="Epic"),
            with_(issue("BASE-10", "2026-11-20T09:00", "2026-11-28T09:00", "2026-12-02T09:00"), epic="BASE-1"),
            with_(issue("BASE-11", "2026-11-20T09:00", "2026-12-01T09:00"), epic="BASE-2"),
            issue("BASE-12", "2026-12-01T09:00", "2026-12-01T10:00", "2026-12-03T09:00"),  # 沒掛 epic
            issue("PM-1", "2026-11-01T09:00"),   # 已有 epic 連過來
            issue("PM-2", "2026-11-03T09:00"),   # 承諾清單有記
            issue("PM-3", "2026-11-16T09:00"),   # 沒人接手
            with_(issue("PM-4", "2026-11-05T09:00", "2026-11-06T09:00", "2026-11-10T09:00")),  # 已完成
            issue("OTHER-1", "2026-12-01T09:00", "2026-12-01T10:00", "2026-12-02T09:00"),  # 別的 project
        )
        items = [
            {"id": "C-001", "title": "一", "size": "M", "confidence": "high", "status": "in_progress",
             "jira_epic": "BASE-1"},
            {"id": "C-002", "title": "二", "size": "M", "confidence": "high", "status": "planned",
             "jira_request": "PM-2"},
        ]
        with tempfile.TemporaryDirectory() as d:
            m = report.compute(snap, items, TEAM, cfg, Path(d), W49, 1)
        # 只算 BASE 的非 epic ticket：BASE-10、BASE-12
        self.assertEqual(m["tiles"]["completed"]["value"], 2)
        rows = {t["key"]: t for t in m["completed"]}
        self.assertEqual(rows["BASE-10"]["commitment"], "C-001")
        self.assertFalse(rows["BASE-10"]["unplanned"])
        self.assertTrue(rows["BASE-12"]["unplanned"])
        self.assertEqual(m["tiles"]["unplanned"]["value"], 1)
        self.assertEqual([e["key"] for e in m["unmapped_epics"]], ["BASE-2"])
        self.assertEqual([(r["key"], r["age_days"]) for r in m["untriaged_requests"]], [("PM-3", 20)])
        c1 = next(c for c in m["commitments"] if c["id"] == "C-001")
        self.assertEqual((c1["tickets_done"], c1["tickets_total"]), (1, 1))

    def test_biweekly_period(self):
        m = self.compute(snapshot(), span=2)
        self.assertEqual(m["period"], {"start": "2026-11-23", "end": "2026-12-06"})
        self.assertEqual(m["report_id"], "2026-W48_W49")


class RenderTest(unittest.TestCase):
    def test_html_escapes_untrusted_text(self):
        evil = '<script>alert(1)</script>'
        snap = snapshot(issue("A-1", "2026-12-01T09:00", "2026-12-01T10:00", "2026-12-02T09:00",
                              summary=evil))
        with tempfile.TemporaryDirectory() as d:
            m = report.compute(snap, [], TEAM, CONFIG, Path(d), W49, 1)
        html = report.render(m, {"summary": evil, "highlights": [evil]})
        self.assertNotIn(evil, html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("\\u003cscript>", html)  # 內嵌 JSON 也不會提早結束 <script>


if __name__ == "__main__":
    unittest.main()
