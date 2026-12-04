"""Interview-prep layer on top of problems.db: practice attempts, interviews,
and the nightly plan. No Streamlit imports here so it stays unit-testable;
dashboard.py owns the UI.

Tables added (all CREATE IF NOT EXISTS, safe on an existing problems.db):
  attempts    -- one row per problem worked in a practice session
  interviews  -- upcoming/past interviews, entered by hand or imported from a calendar feed
"""

import re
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
GAP_WINDOW_DAYS = 14
# Time estimates when the coach doesn't give one: problems by difficulty, drills flat.
DEFAULT_MINUTES = {"Easy": 15, "Medium": 25, "Hard": 40}
DEFAULT_DRILL_MINUTES = 20     # gap tags older than this stop counting toward "current" gaps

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
        CREATE TABLE IF NOT EXISTS next_up (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at   TEXT NOT NULL,             -- local ISO timestamp
            attempt_id   INTEGER REFERENCES attempts(id) ON DELETE SET NULL,  -- coaching it came from
            kind         TEXT NOT NULL,             -- problem / drill
            title        TEXT NOT NULL,
            problem_url  TEXT,                      -- set when a suggested problem matches NeetCode/LeetCode
            category     TEXT NOT NULL DEFAULT '',
            difficulty   TEXT,
            description  TEXT NOT NULL DEFAULT '',
            minutes      INTEGER,                   -- time estimate
            status       TEXT NOT NULL DEFAULT 'open',  -- open / done / dismissed
            done_at      TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_attempts_at ON attempts(attempted_at);
        CREATE INDEX IF NOT EXISTS idx_interviews_at ON interviews(scheduled_at);
    """)
    # Columns added after next_up first shipped: which list an item belongs to
    # (coding / design) and the design session it came from.
    cols = {r[1] for r in con.execute("PRAGMA table_info(next_up)")}
    if "track" not in cols:
        con.execute("ALTER TABLE next_up ADD COLUMN track TEXT NOT NULL DEFAULT 'coding'")
    if "design_session_id" not in cols:
        con.execute("ALTER TABLE next_up ADD COLUMN design_session_id INTEGER")
    con.commit()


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


def save_coaching(con, attempt_id: int, feedback: str, gap_tags: Iterable[str], takeaway: str,
                  next_drill=None) -> None:
    """Store the coach's review. Coach tags are merged with any tags you set
    yourself rather than replacing them. A next_drill suggestion is added to
    the Next up list (see add_next_up)."""
    row = con.execute("SELECT gap_tags FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if row is None:
        raise KeyError(attempt_id)
    merged = join_tags(split_tags(row[0]) + [t for t in gap_tags if t in GAP_TAGS])
    con.execute(
        "UPDATE attempts SET coach_feedback=?, gap_tags=?, takeaway=?, coached_at=? WHERE id=?",
        (feedback, merged, takeaway, _now_local(), attempt_id),
    )
    con.commit()
    if next_drill:
        add_next_up(con, next_drill, attempt_id=attempt_id)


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


# ── Next up (coach suggestions) ───────────────────────────────────────────────

def lookup_problem(con, name: str):
    """(url, category, source, difficulty) for an exact, case-insensitive name
    match: tracked problems first, then the NeetCode catalog. Also tries the
    name without a trailing "(NeetCode)" / "(LeetCode 1823)" style note."""
    candidates = [name.strip()]
    stripped = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
    if stripped and stripped != candidates[0]:
        candidates.append(stripped)
    for cand in candidates:
        for table in ("problems", "catalog"):
            try:
                row = con.execute(
                    f"SELECT url, category, source, difficulty FROM {table} WHERE lower(name)=lower(?) LIMIT 1",
                    (cand,),
                ).fetchone()
            except sqlite3.OperationalError:  # table missing on an old DB
                row = None
            if row:
                return row
    return None


def leetcode_url(title: str) -> str:
    """LeetCode's URL slug is the title lowercased with punctuation dropped and
    spaces as hyphens ("Number of Orders in the Backlog" ->
    number-of-orders-in-the-backlog). Used for coach-suggested problems that
    aren't in the NeetCode catalog."""
    # drop a trailing note like "(LeetCode 1801)" or "(#1801)", but keep "Pow(x, n)"
    t = re.sub(r"\s+\((?:leetcode|neetcode|lc|#)[^)]*\)\s*$", "", title.strip(), flags=re.I).lower()
    t = re.sub(r"^\d+\.\s*", "", t)                              # drop "1801. "
    t = re.sub(r"[^a-z0-9\s-]", "", t)
    return "https://leetcode.com/problems/" + re.sub(r"[\s-]+", "-", t).strip("-") + "/"


def normalize_drill(nd) -> Optional[dict]:
    """Accepts the coach's structured next_drill, or a plain string from older
    replies, and returns {kind, title, problem_name, description, minutes}."""
    if not nd:
        return None
    if isinstance(nd, str):
        return {"kind": "drill", "title": nd.strip(), "problem_name": "", "description": nd.strip(), "minutes": None}
    kind = nd.get("kind") if nd.get("kind") in ("problem", "drill") else "drill"
    title = str(nd.get("title") or nd.get("problem_name") or "").strip()
    if not title:
        return None
    minutes = nd.get("minutes")
    return {"kind": kind, "title": title, "problem_name": str(nd.get("problem_name") or "").strip(),
            "description": str(nd.get("description") or "").strip(),
            "minutes": int(minutes) if isinstance(minutes, (int, float)) and minutes > 0 else None}


def add_next_up(con, next_drill, attempt_id: Optional[int] = None, track: str = "coding",
                resolve=None, design_session_id: Optional[int] = None) -> Optional[int]:
    """Add a coach suggestion to the Next up list. Coding problems are matched
    to NeetCode/LeetCode so they get a link; drills become description cards.
    `resolve(d) -> (url, category, difficulty) | None` replaces the coding
    lookup (design.py passes one for its question catalog). Skips duplicates
    of an open item on the same list."""
    d = normalize_drill(next_drill)
    if d is None:
        return None
    url = category = difficulty = None
    if d["kind"] == "problem" and resolve is not None:
        hit = resolve(d)
        if hit:
            url, category, difficulty = hit
    elif d["kind"] == "problem":
        hit = lookup_problem(con, d["problem_name"] or d["title"])
        if hit:
            url, category, _, difficulty = hit
        else:  # not on NeetCode: link to LeetCode by title so the card still has a link
            url = leetcode_url(d["problem_name"] or d["title"])
    minutes = d["minutes"] or (DEFAULT_MINUTES.get(difficulty or "", 25) if d["kind"] == "problem"
                               else DEFAULT_DRILL_MINUTES)
    dup = con.execute(
        "SELECT id FROM next_up WHERE status='open' AND track=? AND (problem_url=? OR lower(title)=lower(?))",
        (track, url, d["title"]),
    ).fetchone()
    if dup:
        return None
    cur = con.execute(
        """INSERT INTO next_up (created_at, attempt_id, kind, title, problem_url, category, difficulty,
                                description, minutes, track, design_session_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (_now_local(), attempt_id, d["kind"], d["title"], url, category or "", difficulty,
         d["description"], minutes, track, design_session_id),
    )
    con.commit()
    return cur.lastrowid


def set_next_up_status(con, item_id: int, status: str) -> None:
    if status not in ("open", "done", "dismissed"):
        raise ValueError(status)
    con.execute("UPDATE next_up SET status=?, done_at=? WHERE id=?",
                (status, None if status == "open" else _now_local(), item_id))
    con.commit()


def _has_table(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _auto_complete_next_up(con) -> None:
    """An open item is done once you've worked on it after it was suggested:
    a review of its link, a logged attempt with the same name, or (design) a
    design session on the same question or title."""
    designs = _has_table(con, "design_sessions")
    rows = con.execute("SELECT id, created_at, problem_url, title, track FROM next_up WHERE status='open'").fetchall()
    for item_id, created, url, title, track in rows:
        hit = None
        if track == "design":
            if designs:
                slug = url.rsplit("/", 1)[-1][:-3] if url and url.endswith(".md") else None
                hit = con.execute("SELECT 1 FROM design_sessions WHERE session_at>=? AND "
                                  "(question_slug=? OR lower(title)=lower(?)) LIMIT 1",
                                  (created, slug, title)).fetchone()
            if hit:
                con.execute("UPDATE next_up SET status='done', done_at=? WHERE id=?", (_now_local(), item_id))
            continue
        if url:
            hit = con.execute("SELECT 1 FROM review_history WHERE problem_url=? AND reviewed_at>=? LIMIT 1",
                              (url, _local_to_utc(created))).fetchone()
        if not hit:
            hit = con.execute("SELECT 1 FROM attempts WHERE lower(problem_name)=lower(?) AND attempted_at>=? LIMIT 1",
                              (title, created)).fetchone()
        if hit:
            con.execute("UPDATE next_up SET status='done', done_at=? WHERE id=?", (_now_local(), item_id))
    con.commit()


def load_next_up(con, track: str = "coding") -> pd.DataFrame:
    """Open coach suggestions for one list, oldest first, with the problem
    or design session they came from."""
    _auto_complete_next_up(con)
    if _has_table(con, "design_sessions"):
        src, join = "COALESCE(a.problem_name, d.title)", "LEFT JOIN design_sessions d ON d.id = n.design_session_id"
    else:
        src, join = "a.problem_name", ""
    return pd.read_sql_query(
        f"""SELECT n.*, {src} AS from_problem
            FROM next_up n LEFT JOIN attempts a ON a.id = n.attempt_id {join}
            WHERE n.status='open' AND n.track=? ORDER BY n.created_at, n.id""",
        con, params=(track,),
    )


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
