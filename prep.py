"""Interview-prep layer on top of problems.db: practice attempts, interviews,
and the nightly plan. No Streamlit imports here so it stays unit-testable;
dashboard.py owns the UI.

Tables added (all CREATE IF NOT EXISTS, safe on an existing problems.db):
  attempts    -- one row per problem worked in a practice session
  interviews  -- upcoming/past interviews, entered by hand or imported from a calendar feed
"""

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

import pandas as pd

# Gap tags match the weak spots identified in past practice. Keep this list
# short and fixed so counts stay meaningful over time (free text goes in notes).
GAP_TAGS = [
    "edge cases",
    "index/loop bugs",
    "data structure choice",
    "pattern recognition",
    "needed hints to finish",
    "complexity analysis",
    "time pressure",
    "misread problem",
]

# One concrete habit per gap tag, shown on the Tonight tab for the top gaps.
DRILLS = {
    "edge cases": "Before coding, write down 5 edge cases (empty, single, duplicates, negatives, bounds) and test 2 of them by hand after.",
    "index/loop bugs": "Say each loop's start, end and update out loud before typing it. Trace a 3-4 element example through the loop by hand.",
    "data structure choice": "For each problem, name 2 candidate data structures and the operation each makes O(1) or O(log n) before picking one.",
    "pattern recognition": "Spend the first 3 minutes listing which patterns could fit and why the others don't.",
    "needed hints to finish": "Hold a 25-minute no-hints rule. If stuck, write down exactly where, then look, then rewrite from scratch.",
    "complexity analysis": "After every solution, state time and space complexity and one way to improve it, before checking.",
    "time pressure": "Run at least one problem tonight on a visible 25-minute timer, talking out loud.",
    "misread problem": "Restate the problem and the expected output for the first example in your own words before planning.",
}

OUTCOMES = ["Solved", "Hint", "Failed"]  # same vocabulary as review_history
INTERVIEW_STATUSES = ["scheduled", "done", "cancelled"]
FOCUS_WINDOW_DAYS = 21   # interviews further out than this don't steer tonight's plan
FOCUS_BOOST = 25.0       # added to score_row() for problems in the next interview's topics
GAP_WINDOW_DAYS = 14     # gap tags older than this stop counting toward "current" gaps

# Common NeetCode categories, offered when tagging an interview's likely topics
# (merged with whatever categories are actually in problems.db).
DEFAULT_CATEGORIES = [
    "Arrays & Hashing", "Two Pointers", "Sliding Window", "Stack", "Binary Search",
    "Linked List", "Trees", "Heap / Priority Queue", "Backtracking", "Tries",
    "Graphs", "Advanced Graphs", "1-D Dynamic Programming", "2-D Dynamic Programming",
    "Greedy", "Intervals", "Math & Geometry", "Bit Manipulation",
]


# ── Schema ────────────────────────────────────────────────────────────────────

def init_prep_tables(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS attempts (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            attempted_at   TEXT NOT NULL,             -- local ISO timestamp
            problem_url    TEXT,                      -- NULL for problems not on NeetCode/LeetCode
            problem_name   TEXT NOT NULL,
            category       TEXT NOT NULL DEFAULT '',
            minutes        INTEGER,                   -- time to a working solution (or until stopped)
            hints          INTEGER NOT NULL DEFAULT 0,
            outcome        TEXT NOT NULL,             -- Solved / Hint / Failed
            approach       TEXT NOT NULL DEFAULT '',
            bugs           TEXT NOT NULL DEFAULT '',
            code           TEXT NOT NULL DEFAULT '',
            notes          TEXT NOT NULL DEFAULT '',
            gap_tags       TEXT NOT NULL DEFAULT '',  -- comma-separated, from GAP_TAGS
            takeaway       TEXT NOT NULL DEFAULT '',
            coach_feedback TEXT NOT NULL DEFAULT '',
            coached_at     TEXT,
            interview_id   INTEGER REFERENCES interviews(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS interviews (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            title         TEXT NOT NULL,              -- e.g. "Voleon technical screen"
            company       TEXT NOT NULL DEFAULT '',
            round         TEXT NOT NULL DEFAULT '',   -- recruiter / tech screen / onsite / system design ...
            scheduled_at  TEXT NOT NULL,              -- local ISO timestamp
            format        TEXT NOT NULL DEFAULT '',
            likely_topics TEXT NOT NULL DEFAULT '',   -- comma-separated categories
            status        TEXT NOT NULL DEFAULT 'scheduled',
            notes         TEXT NOT NULL DEFAULT '',
            source        TEXT NOT NULL DEFAULT 'manual',  -- manual / ics
            external_id   TEXT UNIQUE                 -- calendar UID for imported events, so re-imports update in place
        );
        CREATE INDEX IF NOT EXISTS idx_attempts_at ON attempts(attempted_at);
        CREATE INDEX IF NOT EXISTS idx_interviews_at ON interviews(scheduled_at);
    """)


# ── Helpers ───────────────────────────────────────────────────────────────────

def split_tags(s) -> list:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return []
    return [t.strip() for t in str(s).split(",") if t.strip()]


def join_tags(tags: Iterable[str]) -> str:
    # Dedupe while keeping order, so re-tagging doesn't double-count.
    seen, out = set(), []
    for t in tags:
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return ", ".join(out)


def _now_local() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _local_to_utc(local_iso: str) -> str:
    """review_history stores naive UTC (dashboard.record_review uses utcnow),
    while attempts store local time so practice nights group by your date."""
    return datetime.fromisoformat(local_iso).astimezone(timezone.utc).replace(tzinfo=None).isoformat()


# ── Attempts ──────────────────────────────────────────────────────────────────

def log_attempt(
    con: sqlite3.Connection,
    problem_name: str,
    outcome: str,
    problem_url: Optional[str] = None,
    category: str = "",
    minutes: Optional[int] = None,
    hints: int = 0,
    approach: str = "",
    bugs: str = "",
    code: str = "",
    notes: str = "",
    gap_tags: Iterable[str] = (),
    takeaway: str = "",
    interview_id: Optional[int] = None,
    attempted_at: Optional[str] = None,
    source: str = "neetcode",
) -> int:
    """Insert an attempt. If it has a URL, also record it in review_history so
    the spaced-repetition queue sees tonight's work without a separate click."""
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of {OUTCOMES}, got {outcome!r}")
    if not problem_name.strip():
        raise ValueError("problem_name is required")
    at = attempted_at or _now_local()
    url = (problem_url or "").strip() or None

    cur = con.execute(
        """INSERT INTO attempts (attempted_at, problem_url, problem_name, category, minutes, hints,
                                 outcome, approach, bugs, code, notes, gap_tags, takeaway, interview_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (at, url, problem_name.strip(), category, minutes, hints, outcome, approach, bugs,
         code, notes, join_tags(gap_tags), takeaway, interview_id),
    )
    attempt_id = cur.lastrowid

    if url:
        # Same upsert as dashboard.ensure_tracked: never overwrites an existing row.
        con.execute(
            """INSERT INTO problems (url, name, category, starred, last_accepted, first_seen, last_seen, source)
               VALUES (?, ?, ?, 0, NULL, ?, ?, ?)
               ON CONFLICT(url) DO NOTHING""",
            (url, problem_name.strip(), category or "Uncategorized", at, at, source),
        )
        con.execute(
            "INSERT INTO review_history (problem_url, reviewed_at, result, notes) VALUES (?,?,?,?)",
            (url, _local_to_utc(at), outcome, takeaway or notes),
        )
    con.commit()
    return attempt_id


def save_coaching(con, attempt_id: int, feedback: str, gap_tags: Iterable[str], takeaway: str) -> None:
    """Store the coach's review. Coach tags are merged with any tags you set
    yourself rather than replacing them."""
    row = con.execute("SELECT gap_tags FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if row is None:
        raise KeyError(attempt_id)
    merged = join_tags(split_tags(row[0]) + [t for t in gap_tags if t in GAP_TAGS])
    con.execute(
        "UPDATE attempts SET coach_feedback=?, gap_tags=?, takeaway=?, coached_at=? WHERE id=?",
        (feedback, merged, takeaway, _now_local(), attempt_id),
    )
    con.commit()


def load_attempts(con, days: Optional[int] = None) -> pd.DataFrame:
    if days is None:
        return pd.read_sql_query("SELECT * FROM attempts ORDER BY attempted_at DESC, id DESC", con)
    since = (datetime.now() - timedelta(days=days)).isoformat()
    return pd.read_sql_query(
        "SELECT * FROM attempts WHERE attempted_at >= ? ORDER BY attempted_at DESC, id DESC",
        con, params=(since,),
    )


def gap_counts(attempts: pd.DataFrame) -> pd.Series:
    """How often each gap tag shows up, most frequent first."""
    counts = {}
    for tags in attempts.get("gap_tags", pd.Series(dtype=str)):
        for t in split_tags(tags):
            counts[t] = counts.get(t, 0) + 1
    return pd.Series(counts, dtype=int).sort_values(ascending=False)


def session_summary(attempts: pd.DataFrame) -> pd.DataFrame:
    """One row per practice night: problems, minutes, solved without hints."""
    if attempts.empty:
        return pd.DataFrame(columns=["date", "problems", "minutes", "clean solves"])
    a = attempts.copy()
    a["date"] = a["attempted_at"].str[:10]
    a["clean"] = (a["outcome"] == "Solved") & (a["hints"].fillna(0) == 0)
    out = a.groupby("date").agg(
        problems=("id", "count"),
        minutes=("minutes", lambda m: int(m.fillna(0).sum())),
        **{"clean solves": ("clean", "sum")},
    )
    return out.reset_index().sort_values("date", ascending=False)


# ── Interviews ────────────────────────────────────────────────────────────────

def add_interview(con, title: str, scheduled_at: str, company: str = "", round: str = "",
                  format: str = "", likely_topics: Iterable[str] = (), notes: str = "") -> int:
    cur = con.execute(
        """INSERT INTO interviews (title, company, round, scheduled_at, format, likely_topics, notes)
           VALUES (?,?,?,?,?,?,?)""",
        (title.strip(), company.strip(), round.strip(), scheduled_at, format.strip(),
         join_tags(likely_topics), notes),
    )
    con.commit()
    return cur.lastrowid


def update_interview(con, interview_id: int, **fields) -> None:
    allowed = {"title", "company", "round", "scheduled_at", "format", "likely_topics", "status", "notes"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"unknown fields: {bad}")
    if "likely_topics" in fields and not isinstance(fields["likely_topics"], str):
        fields["likely_topics"] = join_tags(fields["likely_topics"])
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE interviews SET {sets} WHERE id=?", (*fields.values(), interview_id))
    con.commit()


def upcoming_interviews(con, now: Optional[datetime] = None) -> pd.DataFrame:
    now = now or datetime.now()
    # Keep interviews from earlier today visible until the day is over.
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return pd.read_sql_query(
        "SELECT * FROM interviews WHERE status='scheduled' AND scheduled_at >= ? ORDER BY scheduled_at",
        con, params=(start_of_today,),
    )


def all_interviews(con) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM interviews ORDER BY scheduled_at DESC", con)


def days_until(scheduled_at: str, today: Optional[date] = None) -> int:
    today = today or date.today()
    return (datetime.fromisoformat(scheduled_at[:19]).date() - today).days


# ── Nightly plan ──────────────────────────────────────────────────────────────

def focus_topics(upcoming: pd.DataFrame, today: Optional[date] = None) -> tuple:
    """(interview row or None, list of categories) for the soonest interview
    inside FOCUS_WINDOW_DAYS that has likely topics set."""
    for _, row in upcoming.iterrows():
        if days_until(row["scheduled_at"], today) > FOCUS_WINDOW_DAYS:
            break
        topics = split_tags(row["likely_topics"])
        if topics:
            return row, topics
    return None, []


def make_plan_scorer(base: Callable, focus: Iterable[str]) -> Callable:
    """Wrap dashboard.score_row so problems in the next interview's topics
    jump the queue. Everything else keeps its normal spaced-repetition score."""
    focus = set(focus)

    def score(row) -> float:
        s = base(row)
        if row.get("category") in focus:
            s += FOCUS_BOOST
        return s
    return score


def new_focus_problems(catalog: pd.DataFrame, problems: pd.DataFrame, focus: Iterable[str],
                       limit: int = 3) -> pd.DataFrame:
    """Untried catalog problems in the focus categories, Mediums first: the
    screen is most likely to be medium difficulty, and fresh problems tell
    you more than re-solving ones you've seen."""
    focus = list(focus)
    if catalog.empty or not focus:
        return catalog.head(0)
    pool = catalog[catalog["category"].isin(focus) & ~catalog["url"].isin(set(problems["url"]))].copy()
    if "completed" in pool.columns:  # NeetCode's own checkbox, from tracker.py
        pool = pool[pool["completed"].fillna(0).astype(int) == 0]
    if pool.empty:
        return pool
    rank = {"Medium": 0, "Easy": 1, "Hard": 2}
    pool["_r"] = pool["difficulty"].map(rank).fillna(1)
    # Spread picks across focus categories instead of taking 3 from the first one.
    pool["_n"] = pool.sort_values("_r").groupby("category").cumcount()
    return pool.sort_values(["_n", "_r"]).head(limit).drop(columns=["_r", "_n"])


def top_drills(gaps: pd.Series, n: int = 2) -> list:
    """[(tag, count, drill)] for the most frequent recent gaps."""
    return [(tag, int(cnt), DRILLS.get(tag, "")) for tag, cnt in gaps.head(n).items()]
