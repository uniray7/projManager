"""fetch_jira.py 的單元測試：用假的 client，確認輸出符合快照格式，且 report.py 讀得了。"""
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_jira as fj  # noqa: E402
import pm  # noqa: E402
import report  # noqa: E402

CONFIG = pm.load_yaml(ROOT / "config.yaml")
FUL = {"name": "Fulfillment", "inward": "is fulfilled by", "outward": "fulfills"}
STATUSES = [
    {"id": "1", "name": "To Do", "statusCategory": {"key": "new"}},
    {"id": "3", "name": "In Progress", "statusCategory": {"key": "indeterminate"}},
    {"id": "10001", "name": "Done", "statusCategory": {"key": "done"}},
]


def st(sid):
    s = next(x for x in STATUSES if x["id"] == sid)
    return {"name": s["name"], "statusCategory": s["statusCategory"]}


def move(when, to):
    return {"created": when, "items": [{"field": "status", "to": to}, {"field": "assignee", "to": "x"}]}


ISSUES = {
    "BDPBase": [
        {"key": "BDPBase-100", "fields": {
            "summary": "Epic", "issuetype": {"name": "Epic"}, "status": st("3"), "labels": [],
            "created": "2026-11-01T09:00:00.000+0800", "resolutiondate": None,
            "issuelinks": [{"type": FUL, "outwardIssue": {"key": "BDPPM-45"}},
                           {"type": {"name": "Relates", "inward": "relates to", "outward": "relates to"},
                            "outwardIssue": {"key": "BDPPM-46"}}]}},
        {"key": "BDPBase-101", "fields": {
            "summary": "Story", "issuetype": {"name": "Story"}, "status": st("10001"), "labels": [],
            "created": "2026-11-20T09:00:00.000+0800", "resolutiondate": "2026-12-03T17:00:00.000+0800",
            "issuelinks": [], "customfield_10008": "BDPBase-100"},
         "changelog": {"histories": [move("2026-11-28T10:00:00.000+0800", "10001"),
                                     move("2026-11-21T10:00:00.000+0800", "3"),
                                     move("2026-11-25T10:00:00.000+0800", "1"),
                                     move("2026-11-26T10:00:00.000+0800", "3")]}},
        {"key": "BDPBase-102", "fields": {
            "summary": "沒掛 epic、直接拉到 done", "issuetype": {"name": "Task"}, "status": st("10001"),
            "labels": ["unplanned"], "created": "2026-12-01T09:00:00.000+0800",
            "resolutiondate": "2026-12-02T09:00:00.000+0800", "issuelinks": []},
         "changelog": {"histories": [move("2026-12-02T09:00:00.000+0800", "10001")]}},
    ],
    "BDPPM": [
        {"key": "BDPPM-45", "fields": {
            "summary": "Request", "issuetype": {"name": "Request"}, "status": st("3"), "labels": [],
            "created": "2026-10-20T09:00:00.000+0800", "resolutiondate": None,
            "issuelinks": [{"type": FUL, "inwardIssue": {"key": "BDPBase-100"}}]}},
    ],
}


class FakeClient:
    def __init__(self):
        self.calls = []

    def get(self, path, **params):
        assert path == "/rest/api/2/status"
        return STATUSES

    def search(self, jql, fields, expand=None, limit=None):
        self.calls.append((jql, fields, expand))
        project = jql.split('"')[1]
        return iter(ISSUES[project])


PROFILE = {"story_epic_link": {"field": "customfield_10008"},
           "started_source": "changelog", "resolved_source": "resolutiondate"}
NOW = dt.datetime(2026, 12, 7, 8, 0)


class FetchTest(unittest.TestCase):
    def test_snapshot(self):
        client = FakeClient()
        snap = fj.fetch(client, PROFILE, CONFIG, 98, NOW)
        by = {i["key"]: i for i in snap["issues"]}
        self.assertEqual(snap["schema_version"], report.SNAPSHOT_SCHEMA_VERSION)
        self.assertEqual(by["BDPBase-100"]["type"], "Epic")
        self.assertEqual(by["BDPBase-100"]["links"], ["BDPPM-45"])  # 不含 relates to
        self.assertIsNone(by["BDPBase-100"]["epic"])
        self.assertEqual(by["BDPPM-45"]["links"], ["BDPBase-100"])
        story = by["BDPBase-101"]
        self.assertEqual(story["epic"], "BDPBase-100")
        self.assertEqual(story["started"], "2026-11-21T10:00:00.000+0800")  # 第一次進 in progress
        self.assertEqual(story["resolved"], "2026-12-03T17:00:00.000+0800")
        self.assertEqual(story["status_category"], "done")
        self.assertIsNone(by["BDPBase-102"]["started"])  # 沒經過 in progress
        self.assertIsNone(by["BDPBase-102"]["epic"])
        self.assertNotIn("assignee", story)
        jql, fields, expand = client.calls[0]
        self.assertIn("updated >= -98d", jql)
        self.assertIn("customfield_10008", fields)
        self.assertEqual(expand, "changelog")

    def test_resolved_from_changelog(self):
        profile = dict(PROFILE, resolved_source="changelog")
        snap = fj.fetch(FakeClient(), profile, CONFIG, 98, NOW)
        story = next(i for i in snap["issues"] if i["key"] == "BDPBase-101")
        self.assertEqual(story["resolved"], "2026-11-28T10:00:00.000+0800")

    def test_report_reads_snapshot(self):
        snap = fj.fetch(FakeClient(), PROFILE, CONFIG, 98, NOW)
        items = [{"id": "C-001", "title": "X", "size": "M", "confidence": "low", "status": "in_progress",
                  "jira_request": "BDPPM-45", "jira_epic": "BDPBase-100"}]
        team = {"members": [{"name": "A", "capacity": 1.0}]}
        m = report.compute(snap, items, team, CONFIG, ROOT / "data", dt.date(2026, 11, 30), 1)
        self.assertEqual(m["untriaged_requests"], [])
        self.assertEqual(m["unmapped_epics"], [])


if __name__ == "__main__":
    unittest.main()
