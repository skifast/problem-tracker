"""Week view: one row per day combining the dated coding plan
(coding_plans/*.json), the active system design plan, interviews, and what
you actually logged that day. No Streamlit here; dashboard.py draws it."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import design

CODING_PLANS = Path(__file__).parent / "coding_plans"


def load_coding_plan() -> Optional[dict]:
    plans = sorted(CODING_PLANS.glob("*.json"))
    return json.loads(plans[0].read_text()) if plans else None


def week_of(today: date, offset: int = 0) -> list:
    """Monday..Sunday of the week containing today, shifted by offset weeks."""
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    return [monday + timedelta(days=i) for i in range(7)]


def _counts_by_day(con, days: list) -> dict:
    """Per local date: attempts logged, clean solves, reviews, design sessions."""
    lo, hi = days[0].isoformat(), (days[-1] + timedelta(days=1)).isoformat()
    out = {d.isoformat(): {"attempts": 0, "clean": 0, "reviews": 0, "design_sessions": 0} for d in days}
    for d, n, clean in con.execute(
            "SELECT substr(attempted_at,1,10), COUNT(*), SUM(outcome='Solved' AND hints=0) FROM attempts "
            "WHERE attempted_at >= ? AND attempted_at < ? GROUP BY 1", (lo, hi)):
        out[d].update(attempts=n, clean=clean or 0)
    for d, n in con.execute(
            "SELECT date(reviewed_at, 'localtime'), COUNT(*) FROM review_history "
            "WHERE result != 'Skip' GROUP BY 1"):
        if d in out:
            out[d]["reviews"] = n
    for d, n in con.execute(
            "SELECT substr(session_at,1,10), COUNT(*) FROM design_sessions "
            "WHERE session_at >= ? AND session_at < ? GROUP BY 1", (lo, hi)):
        out[d]["design_sessions"] = n
    return out


def coding_done(day: dict, counts: dict) -> bool:
    """A coding day is done once the planned problems are logged (attempts or
    reviews both count), or for a reviews-only day, once you've reviewed."""
    if not day or day.get("event"):
        return False
    worked = counts["attempts"] + counts["reviews"]
    need = day.get("problems", 0)
    return worked >= need if need else counts["reviews"] > 0


def week_schedule(con, days: list, today: Optional[date] = None) -> list:
    today = today or date.today()
    cplan = load_coding_plan()
    coding = {d["date"]: d for d in (cplan["days"] if cplan else [])}
    dplan = design.active_plan(con)
    dstatus = design.plan_status(con, dplan, today)
    dsteps = {s["date"]: (i, s) for i, s in enumerate(dplan["steps"]) if "date" in s}
    counts = _counts_by_day(con, days)
    interviews = {}
    for title, at in con.execute("SELECT title, scheduled_at FROM interviews WHERE status != 'cancelled' "
                                 "AND scheduled_at >= ? AND scheduled_at < ?",
                                 (days[0].isoformat(), (days[-1] + timedelta(days=1)).isoformat())):
        interviews.setdefault(at[:10], []).append((title, at[11:16]))
    rows = []
    for d in days:
        key = d.isoformat()
        cday = coding.get(key)
        idx, dstep = dsteps.get(key, (None, None))
        rows.append({
            "date": d, "is_today": d == today, "is_past": d < today,
            "coding": cday, "coding_done": coding_done(cday, counts[key]),
            "design": dstep, "design_idx": idx,
            "design_done": bool(idx is not None and dstatus["flags"][idx]),
            "interviews": interviews.get(key, []), "counts": counts[key],
            "minutes": (cday or {}).get("minutes", 0) + ((dstep or {}).get("minutes", 0)),
        })
    return rows
