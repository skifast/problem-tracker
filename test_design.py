"""Run: python3 -m unittest test_design"""

import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from types import SimpleNamespace

import design
import design_coach as dc
import log_attempt
import prep
from test_prep import FakeClient, fresh_db


def design_db():
    con = fresh_db()
    design.init_design_tables(con)
    return con


class TestContent(unittest.TestCase):
    def test_content_and_lookups(self):
        c = design.load_content()
        self.assertEqual(len(c["framework"]), 7)
        self.assertEqual(sum(f["minutes"] for f in c["framework"]), 45)
        self.assertEqual(design.question_by_title("Design a rate limiter"), "design-rate-limiter")
        self.assertEqual(design.question_by_title("distributed job scheduler"), "design-distributed-job-scheduler")
        self.assertEqual(design.question_by_title("design-tinyurl"), "design-tinyurl")
        self.assertIsNone(design.question_by_title("market data pipeline for researchers"))
        self.assertEqual(design.pattern_slug("Caching"), "caching")
        self.assertIn("d-e-shaw", design.company_pages("Voleon"))
        self.assertEqual(design.company_pages("Stripe"), ["stripe"])
        self.assertEqual(design.company_pages(""), [])

    def test_every_plan_item_resolves(self):
        c = design.load_content()
        for plan in design.all_plans():
            for step in plan["steps"]:
                for it in step["items"]:
                    self.assertIn(it["slug"], c[design.CONTENT_KEYS[it["kind"]]], (plan["slug"], it))
        self.assertEqual(design.all_plans()[0]["slug"], "voleon-3-week")


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.con = design_db()

    def test_log_with_scores_by_number_and_name(self):
        sid = design.log_session(self.con, question="rate limiter", kind="mock", minutes=47,
                                 scores={1: 3, "Estimation": 2, "deep dive": 1},
                                 patterns_used=["Caching"], patterns_missed=["consistent-hashing"],
                                 gap_tags=["estimation"])
        r = design.load_sessions(self.con).iloc[0]
        self.assertEqual((r["id"], r["question_slug"], r["s1"], r["s2"], r["s6"]), (sid, "design-rate-limiter", 3, 2, 1))
        self.assertTrue(r[["s3", "s4", "s5", "s7"]].isna().all())
        self.assertEqual(design.missed_patterns(design.load_sessions(self.con)), {"consistent-hashing": 1})
        self.assertAlmostEqual(design.session_average(r), 2.0)

    def test_custom_prompt_and_validation(self):
        design.log_session(self.con, title="Market data pipeline for researchers", scores={7: 4})
        self.assertIsNone(design.load_sessions(self.con).iloc[0]["question_slug"])
        for bad in [dict(title="x", scores={8: 3}), dict(title="x", scores={1: 5}),
                    dict(title="x", gap_tags=["vibes"]), dict(title="x", kind="nap"), dict()]:
            with self.assertRaises(ValueError):
                design.log_session(self.con, **bad)

    def test_step_averages_and_weakest(self):
        design.log_session(self.con, title="a", scores={1: 4, 2: 1, 7: 2})
        design.log_session(self.con, title="b", scores={1: 4, 2: 2, 7: 3})
        weak = design.weakest_steps(design.load_sessions(self.con))
        self.assertEqual(weak[0], ("Estimation", 1.5))
        self.assertEqual(weak[1], ("Bottlenecks and trade-offs", 2.5))


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.con = design_db()
        self.plan = design.get_plan("voleon-3-week")

    def test_dated_plan_today_and_behind(self):
        st = design.plan_status(self.con, self.plan, today=date(2026, 12, 6))
        self.assertEqual(self.plan["steps"][st["current"]]["date"], "2026-12-06")
        self.assertEqual(len(st["behind"]), 2)          # Dec 4 and Dec 5 not done
        for it in self.plan["steps"][0]["items"]:
            design.set_item_done(self.con, "voleon-3-week", design.item_key(it), True)
        st = design.plan_status(self.con, self.plan, today=date(2026, 12, 6))
        self.assertEqual(len(st["behind"]), 1)
        self.assertEqual(st["completed"], 1)

    def test_question_step_ticks_from_session_and_rest_day_not_behind(self):
        design.log_session(self.con, question="design-rate-limiter")
        st = design.plan_status(self.con, self.plan, today=date(2026, 12, 18))
        idx = next(i for i, s in enumerate(self.plan["steps"]) if s["date"] == "2026-12-11")
        self.assertTrue(st["flags"][idx])
        off = next(i for i, s in enumerate(self.plan["steps"]) if s["date"] == "2026-12-17")
        self.assertNotIn(off, st["behind"])

    def test_undated_roadmap_current_is_first_open_step(self):
        p = design.get_plan("2-week-plan")
        st = design.plan_status(self.con, p)
        self.assertEqual(st["current"], 0)
        self.assertEqual(st["behind"], [])

    def test_suggestions(self):
        today = date(2026, 12, 10)  # rate limiter (Dec 11) and cache (Dec 13) are within a week
        picks = dict(design.suggest_questions(self.con, design.load_sessions(self.con), self.plan, "Voleon", today))
        self.assertIn("design-rate-limiter", picks)
        self.assertIn("in your plan", picks["design-rate-limiter"].lower())
        # just practiced -> held back; weak missed pattern boosts questions that use it
        design.log_session(self.con, question="design-rate-limiter", scores={1: 1, 2: 1},
                           patterns_missed=["message-queues"], session_at="2026-12-09T20:00:00")
        picks = dict(design.suggest_questions(self.con, design.load_sessions(self.con), self.plan, "Voleon",
                                              today, limit=10))
        self.assertNotIn("design-rate-limiter", picks)
        self.assertTrue(any("message queues" in why for why in picks.values()))


class TestDesignNextUp(unittest.TestCase):
    def setUp(self):
        self.con = design_db()
        self.sid = design.log_session(self.con, question="design-rate-limiter")

    def test_problem_drill_tracks_and_auto_complete(self):
        design.save_design_coaching(self.con, self.sid, "fb", ["estimation", "nope"], "tk", next_drill={
            "kind": "problem", "title": "Design a distributed cache (Redis)", "problem_name": "Design a distributed cache (Redis)",
            "description": "eviction + sharding", "minutes": 0})
        design.add_design_next_up(self.con, {"kind": "drill", "title": "Estimation reps", "problem_name": "",
                                             "description": "Size 3 systems in 10 minutes each.", "minutes": 30})
        items = prep.load_next_up(self.con, track="design")
        self.assertEqual(list(items["title"]), ["Design a distributed cache (Redis)", "Estimation reps"])
        self.assertTrue(items.iloc[0]["problem_url"].endswith("questions/design-distributed-cache.md"))
        self.assertEqual(items.iloc[0]["minutes"], design.SESSION_MINUTES)
        self.assertEqual(items.iloc[0]["from_problem"], "Design a rate limiter")
        self.assertTrue(prep.load_next_up(self.con).empty)      # coding list unaffected
        self.assertEqual(design.load_sessions(self.con).iloc[0]["gap_tags"], "estimation")
        design.log_session(self.con, question="distributed cache")
        self.assertEqual(list(prep.load_next_up(self.con, track="design")["title"]), ["Estimation reps"])

    def test_old_next_up_table_is_migrated(self):
        con = fresh_db()
        con.execute("DROP TABLE next_up")
        con.execute("CREATE TABLE next_up (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, "
                    "attempt_id INTEGER, kind TEXT NOT NULL, title TEXT NOT NULL, problem_url TEXT, "
                    "category TEXT NOT NULL DEFAULT '', difficulty TEXT, description TEXT NOT NULL DEFAULT '', "
                    "minutes INTEGER, status TEXT NOT NULL DEFAULT 'open', done_at TEXT)")
        con.execute("INSERT INTO next_up (created_at, kind, title) VALUES ('2026-12-04T05:00:00','problem','Task Scheduler')")
        design.init_design_tables(con)
        self.assertEqual(list(prep.load_next_up(con)["title"]), ["Task Scheduler"])   # kept on the coding list


class TestDesignCoach(unittest.TestCase):
    SESSION = dict(title="Design a rate limiter", question_slug="design-rate-limiter", kind="mock", minutes=50,
                   s1=3, s2=1, s5=3, s6=2, patterns_missed="consistent-hashing", missed="never sized the counters")

    def test_prompt_has_budgets_patterns_and_company(self):
        p = dc.build_prompt(self.SESSION, {"Estimation": 1.5}, {"consistent-hashing": 2}, ["Retries"], "Voleon")
        self.assertIn("2. Estimation (budget 3 min): 1", p)
        self.assertIn("3. API (budget 4 min): not reached", p)
        self.assertIn("Patterns the reference walkthrough uses", p)
        self.assertIn("Patterns missed: Consistent hashing", p)
        self.assertIn("interviewers probe", p)
        self.assertIn("Design a distributed job scheduler (like Cron)", p)

    def test_review_with_fake_client(self):
        fake = FakeClient(json.dumps({"gap_tags": ["estimation", "edge cases"], "takeaway": "Size it first",
                                      "feedback": "f", "next_drill": {"kind": "drill", "title": "Estimation reps",
                                      "problem_name": "", "description": "d", "minutes": 20}}))
        r = dc.review(self.SESSION, client=fake)
        self.assertEqual(r["gap_tags"], ["estimation"])
        self.assertEqual(fake.calls[0]["output_config"]["format"]["schema"], dc.SCHEMA)
        self.assertIn("design Next up", dc.format_feedback(r))


class TestCLI(unittest.TestCase):
    def test_design_item_with_coaching(self):
        d = tempfile.mkdtemp()
        db = os.path.join(d, "problems.db")
        mem = fresh_db()
        disk = sqlite3.connect(db)
        mem.backup(disk)
        disk.close()
        path = os.path.join(d, "in.json")
        open(path, "w").write(json.dumps([{"type": "design", "question": "job scheduler", "kind": "mock",
            "minutes": 45, "scores": {"Requirements and scope": 3, "estimation": 2},
            "patterns_missed": ["Leader election"], "coach": {"feedback": "f", "gap_tags": ["failure handling"],
            "takeaway": "Fail every box out loud", "next_drill": {"kind": "problem",
            "title": "Design a GPU cluster scheduler", "problem_name": "Design a GPU cluster scheduler",
            "description": "", "minutes": 45}}}]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(log_attempt.main([path, "--db", db]), 0)
        res = json.loads(out.getvalue())["attempts"][0]
        self.assertEqual(res["catalog_question"], "design-distributed-job-scheduler")
        con = sqlite3.connect(db)
        self.assertEqual(con.execute("SELECT s1, s2, patterns_missed, gap_tags FROM design_sessions").fetchone(),
                         (3, 2, "leader-election", "failure handling"))
        self.assertEqual(con.execute("SELECT track, title FROM next_up").fetchone(),
                         ("design", "Design a GPU cluster scheduler"))


if __name__ == "__main__":
    unittest.main()
