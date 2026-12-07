"""pm.py 排程邏輯的單元測試。執行：python -m unittest discover -s tests"""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pm  # noqa: E402

PLANNING = {
    "focus_factor": 1.0,
    "size_effort_weeks": {"S": 1, "M": 2, "L": 4, "XL": 8},
    "default_people": {"S": 1, "M": 1, "L": 1, "XL": 1},
    "confidence_multiplier": {"high": 1.0, "medium": 1.5, "low": 2.0},
    "horizon_weeks": 52,
}
TEAM = {"members": [{"name": "A"}, {"name": "B"}]}  # 每週 2 人週
MONDAY = dt.date(2027, 1, 4)


def item(iid, size="M", conf="high", status="planned", **kw):
    return {"id": iid, "title": iid, "size": size, "confidence": conf, "status": status, **kw}


def by_id(rows):
    return {r["id"]: r for r in rows}


class PlanTest(unittest.TestCase):
    def test_priority_order_takes_capacity_first(self):
        # 3 個 M（各 2 人週、每週最多 1 人）；2 人產能 → 前兩個先做，第三個等
        rows = by_id(pm.plan([item("X"), item("Y"), item("Z")], TEAM, PLANNING, MONDAY))
        self.assertEqual(rows["X"]["start"], MONDAY)
        self.assertEqual(rows["Y"]["start"], MONDAY)
        self.assertEqual(rows["Z"]["start"], MONDAY + dt.timedelta(weeks=2))
        self.assertEqual(rows["X"]["finish_expected"], MONDAY + dt.timedelta(days=14))

    def test_dependency_waits_for_finish(self):
        rows = by_id(pm.plan([item("X"), item("Y", depends_on=["X"])], TEAM, PLANNING, MONDAY))
        self.assertGreaterEqual(rows["Y"]["start"], rows["X"]["finish_expected"])

    def test_blocked_and_dependents_are_unscheduled(self):
        items = [item("X", status="blocked"), item("Y", depends_on=["X"]), item("Z")]
        rows = by_id(pm.plan(items, TEAM, PLANNING, MONDAY))
        self.assertEqual(rows["X"]["status"], "unscheduled")
        self.assertEqual(rows["Y"]["status"], "unscheduled")
        self.assertEqual(rows["Z"]["start"], MONDAY)

    def test_done_dependency_is_satisfied(self):
        items = [item("X", status="done"), item("Y", depends_on=["X"])]
        rows = by_id(pm.plan(items, TEAM, PLANNING, MONDAY))
        self.assertEqual(rows["Y"]["start"], MONDAY)
        self.assertNotIn("X", rows)

    def test_deadline_status(self):
        items = [
            item("OK", deadline=MONDAY + dt.timedelta(days=30)),
            item("RISK", conf="low", deadline=MONDAY + dt.timedelta(days=20)),
            item("LATE", deadline=MONDAY + dt.timedelta(days=7)),
        ]
        team = {"members": [{"name": n} for n in "ABC"]}
        rows = by_id(pm.plan(items, team, PLANNING, MONDAY))
        self.assertEqual(rows["OK"]["status"], "ok")
        self.assertEqual(rows["RISK"]["status"], "at_risk")
        self.assertEqual(rows["LATE"]["status"], "late")

    def test_start_after(self):
        later = MONDAY + dt.timedelta(weeks=3)
        rows = by_id(pm.plan([item("X", start_after=later)], TEAM, PLANNING, MONDAY))
        self.assertEqual(rows["X"]["start"], later)

    def test_weekend_today_starts_next_monday(self):
        saturday = MONDAY - dt.timedelta(days=2)
        rows = by_id(pm.plan([item("X")], TEAM, PLANNING, saturday))
        self.assertEqual(rows["X"]["start"], MONDAY)


class ImpactTest(unittest.TestCase):
    def test_inserting_at_top_delays_lower_items(self):
        items = [item("X"), item("Y"), item("Z", deadline=MONDAY + dt.timedelta(days=28))]
        new = item("NEW", size="L")
        result = pm.impact(items, TEAM, PLANNING, MONDAY, new, at=1, before=None, after=None)
        shifted = {s["id"]: s for s in result["shifted"]}
        self.assertIn("Z", shifted)
        self.assertGreater(shifted["Z"]["shift_days"], 0)
        self.assertEqual(result["new_item"]["start"], MONDAY)

    def test_inserting_at_bottom_changes_nothing(self):
        items = [item("X"), item("Y")]
        result = pm.impact(items, TEAM, PLANNING, MONDAY, item("NEW"), at=None, before=None, after="Y")
        self.assertEqual(result["shifted"], [])

    def test_worsened_status_reported(self):
        items = [item("X", deadline=MONDAY + dt.timedelta(days=14))]
        team = {"members": [{"name": "A"}]}
        result = pm.impact(items, team, PLANNING, MONDAY, item("NEW"), at=1, before=None, after=None)
        self.assertEqual([s["id"] for s in result["worsened"]], ["X"])


class ValidateTest(unittest.TestCase):
    CONFIG = {"planning": PLANNING}

    def test_detects_errors(self):
        items = [item("X", size="XXL"), item("X"), item("Y", depends_on=["NOPE"])]
        errors, _ = pm.validate(items, TEAM, self.CONFIG)
        text = "\n".join(errors)
        self.assertIn("size", text)
        self.assertIn("id 重複", text)
        self.assertIn("NOPE", text)

    def test_jira_keys(self):
        items = [item("X", jira_epic="BDPBase-12"), item("Y", jira_epic="BDPBase-12"),
                 item("Z", jira_request="not a key")]
        text = "\n".join(pm.validate(items, TEAM, self.CONFIG)[0])
        self.assertIn("BDPBase-12 被多個承諾使用", text)
        self.assertIn("不是 Jira 編號", text)

    def test_next_id(self):
        self.assertEqual(pm.next_id([item("C-007"), item("C-012")]), "C-013")
        self.assertEqual(pm.next_id([]), "C-001")


if __name__ == "__main__":
    unittest.main()
