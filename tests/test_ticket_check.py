"""ticket_check.py 的單元測試。執行：python -m unittest discover -s tests"""
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pm  # noqa: E402
import ticket_check as tc  # noqa: E402

CONFIG = pm.load_yaml(ROOT / "config.yaml")
RULES = CONFIG["ticket_check"]
FUL = {"name": "Fulfillment", "inward": "is fulfilled by", "outward": "fulfills"}
TODAY = dt.date(2026, 12, 7)


def issue(key, **fields):
    base = {"summary": key, "description": "", "status": {"name": "Open", "statusCategory": {"key": "new"}},
            "labels": [], "issuelinks": [], "created": "2026-11-27T10:00:00.000+0800"}
    base.update(fields)
    return {"key": key, "id": key.split("-")[1], "fields": base}


LONG = "這是一段夠長的描述。" * 20


class EvidenceTest(unittest.TestCase):
    def check(self, remote=(), dev=None, **fields):
        return tc.check_done_story(issue("S-1", **fields), RULES["story_done"], list(remote), dev, None, "")

    def test_no_evidence(self):
        self.assertEqual(self.check(description="改好了")["flags"], ["沒有留 PR 或文件"])

    def test_pr_in_comment(self):
        r = self.check(comment={"comments": [{"body": "見 [PR|https://git.x/projects/A/repos/b/pull-requests/12]"}]})
        self.assertEqual(r["flags"], [])
        self.assertEqual(r["evidence"]["pr_links"], ["https://git.x/projects/A/repos/b/pull-requests/12"])

    def test_gitlab_mr_in_description(self):
        self.assertEqual(self.check(description="MR: https://gitlab.x/g/p/-/merge_requests/3")["flags"], [])

    def test_doc_remote_link(self):
        r = self.check(remote=[{"object": {"url": "https://confluence.x/display/BDP/guide"}}])
        self.assertEqual(r["flags"], [])
        self.assertEqual(r["evidence"]["doc_links"], ["https://confluence.x/display/BDP/guide"])

    def test_attachment_and_dev_status_and_exempt(self):
        self.assertEqual(self.check(attachment=[{"filename": "a.png"}])["flags"], [])
        self.assertEqual(self.check(dev=2)["flags"], [])
        self.assertEqual(self.check(dev=0)["flags"], ["沒有留 PR 或文件"])
        self.assertEqual(self.check(labels=["no-pr"])["flags"], [])

    def test_unrelated_url_is_not_evidence(self):
        self.assertEqual(self.check(description="參考 https://example.com/blog")["flags"], ["沒有留 PR 或文件"])


class RequestEpicTest(unittest.TestCase):
    def test_links_both_directions(self):
        f = {"issuelinks": [{"type": FUL, "inwardIssue": {"key": "B-1"}},
                            {"type": FUL, "outwardIssue": {"key": "B-2"}},
                            {"type": {"name": "Relates", "inward": "relates to", "outward": "relates to"},
                             "outwardIssue": {"key": "B-3"}}]}
        self.assertEqual(tc.fulfil_links(f, "is fulfilled by"), ["B-1", "B-2"])

    def test_request_rules(self):
        rules = RULES["request"]
        r = tc.check_request(issue("PM-1", description="短"), rules, "is fulfilled by", "BASE", TODAY, "")
        self.assertIn("描述太短（1 字）", r["flags"])
        self.assertIn("沒填期限（due date）", r["flags"])
        self.assertEqual(r["age_days"], 10)
        confirmed = {"name": rules["confirmed_statuses"][0], "statusCategory": {"key": "indeterminate"}}
        r = tc.check_request(issue("PM-2", description=LONG, duedate="2027-01-01", status=confirmed),
                             rules, "is fulfilled by", "BASE", TODAY, "")
        self.assertEqual(r["flags"], [f"已確認（{confirmed['name']}）但還沒有 epic"])
        r = tc.check_request(issue("PM-3", description=LONG, duedate="2027-01-01", status=confirmed,
                                   issuelinks=[{"type": FUL, "inwardIssue": {"key": "BASE-9"}}]),
                             rules, "is fulfilled by", "BASE", TODAY, "")
        self.assertEqual(r["flags"], [])

    def test_epic_rules(self):
        doing = {"name": "In Progress", "statusCategory": {"key": "indeterminate"}}
        r = tc.check_epic(issue("BASE-1", description=LONG, status=doing), RULES["epic"],
                          "is fulfilled by", "PM", 0, "")
        self.assertEqual(r["flags"], ["沒有連回 request（is fulfilled by）", "進行中，但底下沒有 story"])
        r = tc.check_epic(issue("BASE-2", description=LONG, status=doing,
                                issuelinks=[{"type": FUL, "outwardIssue": {"key": "PM-1"}}]),
                          RULES["epic"], "is fulfilled by", "PM", 3, "")
        self.assertEqual(r["flags"], [])


class FlowTest(unittest.TestCase):
    def test_parse_since(self):
        self.assertEqual(tc.parse_since("1d", TODAY, None), dt.date(2026, 12, 6))
        self.assertEqual(tc.parse_since(None, TODAY, "2026-12-01"), dt.date(2026, 12, 1))
        self.assertEqual(tc.parse_since(None, TODAY, None), dt.date(2026, 11, 30))

    def test_review_cache(self):
        source = tc.FixtureSource(ROOT / "examples" / "demo" / "jira_fixture.json")
        cache = {"reviews": {}}
        found = tc.collect(source, CONFIG, cache, dt.date(2026, 12, 1), TODAY)
        self.assertEqual(len(found["done_stories"]), 6)  # 不含 11/25 完成的
        self.assertTrue(all(r["needs_review"] for r in found["requests"]))
        flagged = {r["key"] for r in found["done_stories"] if r["flags"]}
        self.assertEqual(flagged, {"BDPBase-162", "BDPBase-165"})

        tc.apply_reviews(found, [{"key": "BDPPM-42", "clear": False, "missing": ["沒寫驗收"]}], cache)
        md = tc.render_markdown(found)
        self.assertIn("沒寫驗收", md)
        self.assertIn("（AI 尚未判讀）", md)

        # 第二次：描述沒改的不再判讀；描述改了的要重新判讀
        again = tc.collect(source, CONFIG, cache, dt.date(2026, 12, 1), TODAY)
        by = {r["key"]: r for r in again["requests"]}
        self.assertFalse(by["BDPPM-42"]["needs_review"])
        self.assertEqual(by["BDPPM-42"]["description"], "")
        source.d["requests"][2]["fields"]["description"] = "補上了：" + LONG
        third = tc.collect(source, CONFIG, cache, dt.date(2026, 12, 1), TODAY)
        self.assertTrue({r["key"]: r for r in third["requests"]}["BDPPM-42"]["needs_review"])


class JiraSourceTest(unittest.TestCase):
    """JiraSource 送出的 JQL 與欄位；用假的 client 記錄呼叫。"""

    class FakeClient:
        def __init__(self):
            self.jql = []

        def search(self, jql, fields, expand=None, limit=None):
            self.jql.append((jql, fields))
            return iter([])

        def count(self, jql):
            self.jql.append((jql, None))
            return 0

        def get(self, path, **params):
            raise RuntimeError("no dev-status")

    def test_queries(self):
        client = self.FakeClient()
        profile = {"story_epic_link": {"field": "customfield_10008"}, "resolved_source": "resolutiondate"}
        src = tc.JiraSource(client, profile, CONFIG)
        src.open_requests()
        src.story_count("BDPBase-11")
        src.done_stories(dt.date(2026, 12, 1))
        jqls = [j for j, _ in client.jql]
        self.assertIn('project = "BDPPM" AND statusCategory != Done', jqls[0])
        self.assertIn("cf[10008] = BDPBase-11", jqls[1])
        self.assertIn('resolved >= "2026-12-01"', jqls[2])
        self.assertIn("customfield_10008", client.jql[2][1])
        self.assertIsNone(src.dev_status_prs({"id": "1"}))
        self.assertEqual(src.remote_links("X-1"), [])

    def test_changelog_fallback(self):
        src = tc.JiraSource(self.FakeClient(), {"resolved_source": "changelog"}, CONFIG)
        src.done_stories(dt.date(2026, 12, 1))
        self.assertIn('status CHANGED AFTER "2026-12-01"', src.c.jql[0][0])


if __name__ == "__main__":
    unittest.main()
