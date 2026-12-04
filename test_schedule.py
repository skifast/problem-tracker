"""Run: python3 -m unittest test_schedule"""

import unittest
from datetime import date

import design
import prep
import schedule
from test_prep import fresh_db


class TestWeek(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()
        design.init_design_tables(self.con)

    def test_week_bounds(self):
        days = schedule.week_of(date(2026, 12, 4))          # a Friday
        self.assertEqual((days[0], days[-1]), (date(2026, 11, 30), date(2026, 12, 6)))
        self.assertEqual(schedule.week_of(date(2026, 12, 4), 2)[0], date(2026, 12, 14))

    def test_screen_week_combines_plans_and_interview(self):
        prep.add_interview(self.con, "Voleon technical screen", "2026-12-17T10:00:00")
        rows = {r["date"]: r for r in schedule.week_schedule(
            self.con, schedule.week_of(date(2026, 12, 17)), today=date(2026, 12, 17))}
        screen = rows[date(2026, 12, 17)]
        self.assertTrue(screen["is_today"])
        self.assertEqual(screen["interviews"], [("Voleon technical screen", "10:00")])
        self.assertEqual(screen["minutes"], 0)
        self.assertEqual(rows[date(2026, 12, 18)]["design"]["title"], "Timed question: distributed job scheduler")
        self.assertTrue(rows[date(2026, 12, 15)]["coding"].get("mock"))

    def test_done_flags_from_logged_work(self):
        prep.log_attempt(self.con, "a", "Solved", attempted_at="2026-12-04T20:00:00")
        prep.log_attempt(self.con, "b", "Hint", hints=1, attempted_at="2026-12-04T21:00:00")
        for it in design.get_plan("voleon-3-week")["steps"][0]["items"]:
            design.set_item_done(self.con, "voleon-3-week", design.item_key(it), True)
        rows = {r["date"]: r for r in schedule.week_schedule(
            self.con, schedule.week_of(date(2026, 12, 4)), today=date(2026, 12, 5))}
        fri = rows[date(2026, 12, 4)]
        self.assertTrue(fri["coding_done"] and fri["design_done"] and fri["is_past"])
        self.assertEqual(fri["counts"]["clean"], 1)
        self.assertFalse(rows[date(2026, 12, 5)]["coding_done"])
        self.assertIsNone(rows[date(2026, 11, 30)]["coding"])      # before the plan starts

    def test_reviews_only_day(self):
        self.assertTrue(schedule.coding_done({"problems": 0}, {"attempts": 0, "reviews": 3}))
        self.assertFalse(schedule.coding_done({"problems": 0}, {"attempts": 0, "reviews": 0}))
        self.assertFalse(schedule.coding_done({"event": True}, {"attempts": 5, "reviews": 5}))


if __name__ == "__main__":
    unittest.main()
