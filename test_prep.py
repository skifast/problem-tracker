"""Run: python3 -m unittest test_prep

Covers prep.py (attempts, interviews, nightly plan), coach.py (prompt and
reply parsing, with a fake API client) and calendar_ics.py (feed parsing).
"""

import json
import os
import sqlite3
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

import calendar_ics
import log_attempt
import coach
import practice_coach as pc
import dashboard as dash
import prep
import tracker as t


def fresh_db() -> sqlite3.Connection:
    """In-memory DB with tracker.py's schema plus the prep tables."""
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS problems (
            url TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
            starred INTEGER NOT NULL DEFAULT 0, last_accepted TEXT, first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'neetcode', difficulty TEXT, topics TEXT);
        CREATE TABLE IF NOT EXISTS review_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            problem_url TEXT NOT NULL REFERENCES problems(url) ON DELETE CASCADE,
            reviewed_at TEXT NOT NULL, result TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '');
    """)
    prep.init_prep_tables(con)
    return con


class TestAttempts(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()

    def test_attempt_with_url_also_records_review(self):
        url = "https://leetcode.com/problems/find-the-winner-of-the-circular-game/"
        prep.log_attempt(self.con, "Find the Winner of the Circular Game", "Hint",
                         problem_url=url, category="Math & Geometry", minutes=40, hints=1,
                         gap_tags=["index/loop bugs"], takeaway="Wraparound means % len")
        self.assertEqual(self.con.execute("SELECT name FROM problems WHERE url=?", (url,)).fetchone()[0],
                         "Find the Winner of the Circular Game")
        result, notes, at = self.con.execute("SELECT result, notes, reviewed_at FROM review_history").fetchone()
        self.assertEqual((result, notes), ("Hint", "Wraparound means % len"))
        # review_history is UTC like dashboard.record_review, so "reviewed today" keeps working
        utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.assertLess(abs((datetime.fromisoformat(at) - utc_now).total_seconds()), 60)

    def test_attempt_without_url_skips_review_history(self):
        prep.log_attempt(self.con, "Outlier detection (HackerRank)", "Solved")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM review_history").fetchone()[0], 0)
        self.assertEqual(len(prep.load_attempts(self.con)), 1)

    def test_existing_problem_row_is_not_overwritten(self):
        url = "https://neetcode.io/problems/x"
        self.con.execute("INSERT INTO problems (url,name,category,starred,first_seen,last_seen) "
                         "VALUES (?,?,?,1,'2026-01-01','2026-01-01')", (url, "Real Name", "Trees"))
        prep.log_attempt(self.con, "typed name", "Solved", problem_url=url, category="Graphs")
        self.assertEqual(self.con.execute("SELECT name, category, starred FROM problems").fetchone(),
                         ("Real Name", "Trees", 1))

    def test_rejects_bad_outcome_and_blank_name(self):
        with self.assertRaises(ValueError):
            prep.log_attempt(self.con, "x", "Skip")
        with self.assertRaises(ValueError):
            prep.log_attempt(self.con, "  ", "Solved")

    def test_coaching_merges_tags_and_drops_unknown(self):
        aid = prep.log_attempt(self.con, "p", "Hint", gap_tags=["edge cases"])
        prep.save_coaching(self.con, aid, "fb", ["index/loop bugs", "edge cases", "made up"], "tk")
        tags, fb, tk = self.con.execute("SELECT gap_tags, coach_feedback, takeaway FROM attempts").fetchone()
        self.assertEqual(prep.split_tags(tags), ["edge cases", "index/loop bugs"])
        self.assertEqual((fb, tk), ("fb", "tk"))

    def test_gap_counts_and_session_summary(self):
        day = "2026-12-03T21:00:00"
        prep.log_attempt(self.con, "a", "Solved", minutes=20, gap_tags=["edge cases"], attempted_at=day)
        prep.log_attempt(self.con, "b", "Hint", minutes=30, hints=1,
                         gap_tags=["edge cases", "index/loop bugs"], attempted_at=day)
        att = prep.load_attempts(self.con)
        self.assertEqual(prep.gap_counts(att).to_dict(), {"edge cases": 2, "index/loop bugs": 1})
        summary = prep.session_summary(att).iloc[0]
        self.assertEqual((summary["problems"], summary["minutes"], summary["clean solves"]), (2, 50, 1))


class TestNextUp(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()
        self.con.execute("CREATE TABLE catalog (url TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, "
                         "difficulty TEXT, source TEXT NOT NULL DEFAULT 'neetcode', last_seen TEXT NOT NULL, "
                         "completed INTEGER NOT NULL DEFAULT 0)")
        self.con.execute("INSERT INTO catalog VALUES ('https://neetcode.io/problems/task-scheduling','Task Scheduler',"
                         "'Heap / Priority Queue','Medium','neetcode','2026-12-01',0)")
        self.aid = prep.log_attempt(self.con, "Order matching", "Solved")

    def test_problem_is_linked_with_difficulty_estimate(self):
        prep.save_coaching(self.con, self.aid, "fb", [], "tk", next_drill={
            "kind": "problem", "title": "Task Scheduler (NeetCode)", "problem_name": "Task Scheduler (NeetCode)",
            "description": "heap with cooldown", "minutes": 0})
        items = prep.load_next_up(self.con)
        self.assertEqual(len(items), 1)
        it = items.iloc[0]
        self.assertEqual(it["problem_url"], "https://neetcode.io/problems/task-scheduling")
        self.assertEqual(it["category"], "Heap / Priority Queue")
        self.assertEqual(it["minutes"], 25)                 # Medium default when coach gave none
        self.assertEqual(it["from_problem"], "Order matching")

    def test_drill_card_has_no_link_and_duplicates_are_skipped(self):
        drill = {"kind": "drill", "title": "Matching-loop conditions", "problem_name": "",
                 "description": "Write only the while-conditions for 5 order sequences.", "minutes": 15}
        self.assertIsNotNone(prep.add_next_up(self.con, drill, self.aid))
        self.assertIsNone(prep.add_next_up(self.con, drill, self.aid))
        it = prep.load_next_up(self.con).iloc[0]
        self.assertIsNone(it["problem_url"])
        self.assertEqual((it["kind"], it["minutes"]), ("drill", 15))

    def test_unmatched_problem_and_string_drill(self):
        prep.add_next_up(self.con, {"kind": "problem", "title": "Some LeetCode-only problem",
                                    "problem_name": "Some LeetCode-only problem", "description": "", "minutes": 20})
        prep.add_next_up(self.con, "Trace a 4-element example by hand before coding")
        items = prep.load_next_up(self.con)
        self.assertEqual(list(items["kind"]), ["problem", "drill"])
        self.assertEqual(items.iloc[0]["problem_url"], "https://leetcode.com/problems/some-leetcode-only-problem/")
        self.assertTrue(pd.isna(items.iloc[1]["problem_url"]))
        self.assertEqual(items.iloc[1]["minutes"], prep.DEFAULT_DRILL_MINUTES)

    def test_leetcode_url_slugs(self):
        self.assertEqual(prep.leetcode_url("Number of Orders in the Backlog (LeetCode 1801)"),
                         "https://leetcode.com/problems/number-of-orders-in-the-backlog/")
        self.assertEqual(prep.leetcode_url("1823. Find the Winner of the Circular Game"),
                         "https://leetcode.com/problems/find-the-winner-of-the-circular-game/")
        self.assertEqual(prep.leetcode_url("Pow(x, n)"), "https://leetcode.com/problems/powx-n/")

    def test_auto_complete_on_review_or_attempt_and_manual_status(self):
        prep.add_next_up(self.con, {"kind": "problem", "title": "Task Scheduler", "problem_name": "Task Scheduler",
                                    "description": "", "minutes": 25})
        prep.add_next_up(self.con, {"kind": "drill", "title": "Loop drill", "problem_name": "",
                                    "description": "x", "minutes": 10})
        prep.add_next_up(self.con, {"kind": "drill", "title": "Edge-case list", "problem_name": "",
                                    "description": "y", "minutes": 10})
        # working Task Scheduler (linked) and logging "Loop drill" complete them
        prep.log_attempt(self.con, "Task Scheduler", "Hint", problem_url="https://neetcode.io/problems/task-scheduling")
        prep.log_attempt(self.con, "loop drill", "Solved")
        self.assertEqual(list(prep.load_next_up(self.con)["title"]), ["Edge-case list"])
        iid = int(prep.load_next_up(self.con).iloc[0]["id"])
        prep.set_next_up_status(self.con, iid, "dismissed")
        self.assertTrue(prep.load_next_up(self.con).empty)


class TestInterviewsAndPlan(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()

    def test_upcoming_excludes_past_and_done(self):
        now = datetime(2026, 12, 3, 21, 0)
        prep.add_interview(self.con, "old", "2026-12-01T10:00:00")
        prep.add_interview(self.con, "earlier today", "2026-12-03T09:00:00")
        done_id = prep.add_interview(self.con, "done", "2026-12-10T10:00:00")
        prep.update_interview(self.con, done_id, status="done")
        prep.add_interview(self.con, "Voleon technical screen", "2026-12-17T10:00:00")
        titles = list(prep.upcoming_interviews(self.con, now=now)["title"])
        self.assertEqual(titles, ["earlier today", "Voleon technical screen"])

    def test_update_rejects_unknown_fields(self):
        iid = prep.add_interview(self.con, "x", "2026-12-17T10:00:00")
        with self.assertRaises(ValueError):
            prep.update_interview(self.con, iid, external_id="hack")

    def test_focus_topics_uses_soonest_interview_with_topics_in_window(self):
        today = date(2026, 12, 3)
        up = pd.DataFrame([
            {"scheduled_at": "2026-12-05T10:00:00", "likely_topics": ""},          # no topics -> skipped
            {"scheduled_at": "2026-12-17T10:00:00", "likely_topics": "Greedy, Heap / Priority Queue"},
        ])
        _, focus = prep.focus_topics(up, today=today)
        self.assertEqual(focus, ["Greedy", "Heap / Priority Queue"])

    def test_focus_topics_ignores_interviews_outside_window(self):
        up = pd.DataFrame([{"scheduled_at": "2027-02-01T10:00:00", "likely_topics": "Greedy"}])
        self.assertEqual(prep.focus_topics(up, today=date(2026, 12, 3)), (None, []))

    def test_plan_scorer_boosts_focus_category_in_queue(self):
        old = (date.today() - timedelta(days=10)).isoformat()
        df = pd.DataFrame([
            dict(url="u1", name="Trees one", category="Trees", starred=0, last_accepted=old,
                 solved_count=1, struggle_count=0, last_result=None, last_reviewed=None),
            dict(url="u2", name="Greedy one", category="Greedy", starred=0, last_accepted=old,
                 solved_count=1, struggle_count=0, last_result=None, last_reviewed=None),
        ])
        plain = dash.build_queue(df, 1, set())
        boosted = dash.build_queue(df, 1, set(), score_fn=prep.make_plan_scorer(dash.score_row, ["Greedy"]))
        self.assertEqual(plain.iloc[0]["url"], "u1")   # tie -> original order
        self.assertEqual(boosted.iloc[0]["url"], "u2")

    def test_new_focus_problems_spread_across_topics_mediums_first(self):
        catalog = pd.DataFrame([
            dict(url="g1", name="G easy", category="Greedy", difficulty="Easy", source="neetcode"),
            dict(url="g2", name="G med", category="Greedy", difficulty="Medium", source="neetcode"),
            dict(url="h1", name="H med", category="Heap / Priority Queue", difficulty="Medium", source="neetcode"),
            dict(url="t1", name="T med", category="Trees", difficulty="Medium", source="neetcode"),
        ])
        problems = pd.DataFrame({"url": ["g2_solved_elsewhere"]})
        picks = prep.new_focus_problems(catalog, problems, ["Greedy", "Heap / Priority Queue"], limit=2)
        self.assertEqual(set(picks["url"]), {"g2", "h1"})


class FakeClient:
    """Mimics anthropic.Anthropic().messages.create for coach._ask."""
    def __init__(self, text):
        self.text, self.calls = text, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=self.text)])


class TestPracticeCoach(unittest.TestCase):
    ATTEMPT = dict(problem_name="Order matching", outcome="Solved", minutes=12, hints=0,
                   approach="two heaps: max-heap of buys, min-heap of sells", bugs="",
                   code="def f(): pass", notes="rewrite after help", category="Heap / Priority Queue")

    def test_prompt_includes_filled_sections_only(self):
        p = pc.build_prompt(self.ATTEMPT, {"edge cases": 3},
                            {"title": "Voleon technical screen", "scheduled_at": "2026-12-17T10:00:00",
                             "likely_topics": "Greedy"})
        self.assertIn("My approach:\ntwo heaps", p)
        self.assertNotIn("Bugs I hit", p)
        self.assertIn("```\ndef f(): pass\n```", p)
        self.assertIn("Voleon technical screen on 2026-12-17", p)
        self.assertIn("edge cases (3)", p)

    def test_prompt_skips_nan_fields(self):
        p = pc.build_prompt(dict(self.ATTEMPT, problem_url=float("nan"), minutes=float("nan")))
        self.assertNotIn("Link:", p)
        self.assertIn("Minutes: not recorded", p)

    def test_parse_reply_with_fence_and_preamble(self):
        reply = 'Here you go:\n```json\n' + json.dumps({
            "gap_tags": ["index/loop bugs", "not a tag"], "takeaway": "Use % len",
            "feedback": "Good.", "next_drill": "LC 1823 again"}) + "\n```"
        r = pc.parse_reply(reply)
        self.assertEqual(r["gap_tags"], ["index/loop bugs"])
        # an older plain-string next_drill still works and becomes a drill
        self.assertEqual(r["next_drill"]["kind"], "drill")
        self.assertEqual(pc.format_feedback(r), "Good.\n\nNext up: LC 1823 again. Added to your Next up list.")

    def test_parse_reply_without_json_raises(self):
        with self.assertRaises(ValueError):
            pc.parse_reply("no json here")

    def test_review_uses_coach_ask_with_schema(self):
        fake = FakeClient(json.dumps({"gap_tags": ["edge cases"], "takeaway": "t", "feedback": "f",
                                      "next_drill": {"kind": "problem", "title": "Task Scheduler",
                                                     "problem_name": "Task Scheduler", "description": "heap + cooldown",
                                                     "minutes": 30}}))
        r = pc.review(self.ATTEMPT, client=fake)
        self.assertEqual(r["gap_tags"], ["edge cases"])
        call = fake.calls[0]
        self.assertEqual(call["model"], coach.MODEL)
        self.assertEqual(call["system"], pc.SYSTEM_PROMPT)
        self.assertEqual(call["output_config"]["format"]["schema"], pc.SCHEMA)
        self.assertEqual(r["next_drill"]["minutes"], 30)


ICS = """BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
UID:voleon-1@google.com\r
DTSTART;TZID=America/Denver:20261217T100000\r
SUMMARY:Voleon technical screen\r
DESCRIPTION:CoderPad\\, 45 min\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:gym@google.com\r
DTSTART:20261217T010000Z\r
SUMMARY:Gym\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:utc@google.com\r
DTSTART:20261218T170000Z\r
SUMMARY:Stripe recruiter \r
 call\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:cx@google.com\r
DTSTART:20261219T170000Z\r
SUMMARY:Onsite interview\r
STATUS:CANCELLED\r
END:VEVENT\r
END:VCALENDAR\r
"""


class TestCalendar(unittest.TestCase):
    def setUp(self):
        self.tz = ZoneInfo("America/Denver")
        self.events = calendar_ics.parse_ics(ICS, local_tz=self.tz)

    def test_parse_times_unfolding_and_escapes(self):
        by_uid = {e["uid"]: e for e in self.events}
        self.assertEqual(by_uid["voleon-1@google.com"]["start"], "2026-12-17T10:00:00")
        self.assertEqual(by_uid["voleon-1@google.com"]["description"], "CoderPad, 45 min")
        self.assertEqual(by_uid["utc@google.com"]["start"], "2026-12-18T10:00:00")  # 17:00Z -> 10:00 MST
        self.assertEqual(by_uid["utc@google.com"]["summary"], "Stripe recruiter call")

    def test_filter_and_import_is_idempotent(self):
        evs = calendar_ics.interview_events(self.events, since=datetime(2026, 12, 3))
        self.assertEqual([e["uid"] for e in evs], ["voleon-1@google.com", "utc@google.com"])
        con = fresh_db()
        self.assertEqual(calendar_ics.import_events(con, evs), (2, 0))
        iid = con.execute("SELECT id FROM interviews WHERE external_id='voleon-1@google.com'").fetchone()[0]
        prep.update_interview(con, iid, likely_topics=["Greedy"])
        self.assertEqual(calendar_ics.import_events(con, evs), (0, 2))
        self.assertEqual(con.execute("SELECT likely_topics FROM interviews WHERE id=?", (iid,)).fetchone()[0],
                         "Greedy")  # in-app edit survives re-import

    def test_fetch_rejects_non_https(self):
        with self.assertRaises(ValueError):
            calendar_ics.fetch_ics("http://example.com/cal.ics")


class TestLogAttemptCLI(unittest.TestCase):
    def setUp(self):
        import tempfile, os
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, "problems.db")
        con = fresh_db()
        disk = sqlite3.connect(self.db)
        con.backup(disk)
        disk.execute("CREATE TABLE catalog (url TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, "
                     "difficulty TEXT, source TEXT NOT NULL DEFAULT 'neetcode', last_seen TEXT NOT NULL, "
                     "completed INTEGER NOT NULL DEFAULT 0)")
        disk.execute("INSERT INTO catalog VALUES ('https://neetcode.io/problems/kth','Kth Largest Element In An Array',"
                     "'Heap / Priority Queue','Medium','neetcode','2026-12-01',0)")
        prep.add_interview(disk, "Voleon technical screen", "2099-12-17T10:00:00", company="Voleon")
        disk.commit(); disk.close()

    def run_cli(self, payload, *flags):
        import io, contextlib
        path = os.path.join(self.dir, "in.json")
        open(path, "w").write(json.dumps(payload))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = log_attempt.main([path, "--db", self.db, *flags])
        return rc, json.loads(out.getvalue())

    def test_catalog_lookup_interview_match_and_coaching(self):
        rc, out = self.run_cli([
            {"problem_name": "kth largest element in an array", "outcome": "Solved", "minutes": 18,
             "interview": "voleon", "gap_tags": ["edge cases"],
             "coach": {"feedback": "Clean.", "gap_tags": ["complexity analysis"], "takeaway": "Size-k min-heap",
                       "next_drill": "Task Scheduler"}},
            {"problem_name": "Order matching", "outcome": "Hint", "hints": 2, "category": "Heap / Priority Queue"},
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(out["attempts"][0]["linked_to"], "https://neetcode.io/problems/kth")
        self.assertEqual(out["attempts"][0]["interview"], "Voleon technical screen")
        con = sqlite3.connect(self.db)
        rows = con.execute("SELECT problem_name, category, gap_tags, takeaway, coach_feedback, interview_id "
                           "FROM attempts ORDER BY id").fetchall()
        self.assertEqual(rows[0][1], "Heap / Priority Queue")
        self.assertEqual(prep.split_tags(rows[0][2]), ["edge cases", "complexity analysis"])
        self.assertEqual(rows[0][3], "Size-k min-heap")
        self.assertIn("Next up: Task Scheduler", rows[0][4])
        self.assertIsNotNone(rows[0][5])
        self.assertEqual(rows[1][0], "Order matching")
        # catalog problem became tracked + reviewed; custom one did not
        self.assertEqual(con.execute("SELECT COUNT(*) FROM review_history").fetchone()[0], 1)

    def test_dry_run_writes_nothing_and_bad_tag_rejects_whole_batch(self):
        rc, out = self.run_cli({"problem_name": "x", "outcome": "Solved"}, "--dry-run")
        self.assertTrue(out["dry_run"])
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            self.run_cli([{"problem_name": "a", "outcome": "Solved"},
                          {"problem_name": "b", "outcome": "Solved", "gap_tags": ["vibes"]}])
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
