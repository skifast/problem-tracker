"""Coding Problem Spaced Repetition Dashboard — run: streamlit run dashboard.py"""

import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

import calendar_ics
import coach
import design
import design_coach
import practice_coach
import prep
import schedule
import skitheme
from blind75 import BLIND_75, BLIND_75_EXTRAS

DESKTOP   = Path(__file__).parent
DB_PATH   = DESKTOP / "problems.db"
CAPACITY_OPTIONS = [3, 5, 8, 12, 20]
OVERDUE_DISPLAY_OPTIONS = [10, 20, 30, 50, 100]
SET_DISPLAY_OPTIONS = [3, 5, 10, 20]
MAX_PER_CATEGORY_PCT_OPTIONS = [20, 40, 60, 80, 100]
DEFAULT_MAX_PER_CATEGORY_PCT = 40

# ── Database ──────────────────────────────────────────────────────────────────
# Schema is owned by tracker.py (the scraper), which creates/upserts
# the `problems` table. This dashboard only adds review_history on top of it.

def db():
    con = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"{DB_PATH.name} not found. Run tracker.py at least once to scrape "
            "and create the problems table before launching the dashboard."
        )
    with db() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS review_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                problem_url TEXT NOT NULL REFERENCES problems(url) ON DELETE CASCADE,
                reviewed_at TEXT NOT NULL,
                result      TEXT NOT NULL,
                notes       TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS weekly_reports (
                week       TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                report     TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS coach_notes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                problem_url TEXT NOT NULL REFERENCES problems(url) ON DELETE CASCADE,
                created_at  TEXT NOT NULL,
                diagnosis   TEXT NOT NULL
            );
        """)
        prep.init_prep_tables(con)  # attempts + interviews (prep.py)
        design.init_design_tables(con)  # system design sessions + roadmap progress (design.py)

# ── Queries ───────────────────────────────────────────────────────────────────

def _table_exists(con, name: str) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None

def load_problems() -> pd.DataFrame:
    """solved_count counts distinct calendar dates the problem was solved
    on, combining two signals that are each incomplete alone: LeetCode/
    NeetCode's own accepted-submission history (accepted_dates, backfilled
    by tracker.py -- a problem solved on the platform but never reviewed
    through this app would otherwise show 0 solves) and this app's own
    in-review "Solved" clicks (review_history -- so marking a problem
    Solved just now counts immediately, without waiting on tracker.py's
    next sync to catch up). Falls back to review_history alone on a DB
    from before accepted_dates existed."""
    with db() as con:
        if _table_exists(con, "accepted_dates"):
            solved_subquery = """
                SELECT problem_url, COUNT(*) AS solved_count FROM (
                    SELECT problem_url, accepted_date AS d FROM accepted_dates
                    UNION
                    SELECT problem_url, date(reviewed_at) AS d FROM review_history WHERE result='Solved'
                ) combined
                GROUP BY problem_url
            """
        else:
            solved_subquery = """
                SELECT problem_url, COUNT(*) AS solved_count
                FROM review_history WHERE result='Solved' GROUP BY problem_url
            """
        return pd.read_sql_query(
            f"""
            SELECT
                p.url, p.name, p.category, p.starred, p.last_accepted, p.source, p.difficulty,
                COALESCE(s.solved_count,   0) AS solved_count,
                COALESCE(st.struggle_count,0) AS struggle_count,
                last_r.result                 AS last_result,
                last_r.reviewed_at            AS last_reviewed,
                last_r.notes                  AS last_notes
            FROM problems p
            LEFT JOIN ({solved_subquery}) s ON s.problem_url = p.url
            LEFT JOIN (
                SELECT problem_url, COUNT(*) AS struggle_count
                FROM review_history WHERE result IN ('Hint','Failed') GROUP BY problem_url
            ) st ON st.problem_url = p.url
            LEFT JOIN (
                SELECT problem_url, result, reviewed_at, notes
                FROM review_history
                WHERE id IN (SELECT MAX(id) FROM review_history GROUP BY problem_url)
            ) last_r ON last_r.problem_url = p.url
            """,
            con,
        )

def load_catalog() -> pd.DataFrame:
    """Every problem in NeetCode's practice catalog tracker.py has ever seen, completed or
    not -- the pool "recommend new problems" draws from. Tolerates a
    problems.db from before this table existed (or one whose catalog scrape
    just hasn't run yet): returns empty rather than crashing the dashboard."""
    columns = ["url", "name", "category", "difficulty", "source", "completed"]
    with db() as con:
        try:
            # `completed` (NeetCode's checkbox) only exists once tracker.py
            # has run since it was added; default to 0 until then.
            present = {r[1] for r in con.execute("PRAGMA table_info(catalog)")}
            select = ", ".join(c if c in present else f"0 AS {c}" for c in columns)
            return pd.read_sql_query(f"SELECT {select} FROM catalog ORDER BY rowid", con)
        except (sqlite3.OperationalError, pd.errors.DatabaseError):
            return pd.DataFrame(columns=columns)

def reviewed_today() -> set:
    today = date.today().isoformat()
    with db() as con:
        rows = con.execute(
            "SELECT DISTINCT problem_url FROM review_history WHERE date(reviewed_at, 'localtime')=?",
            (today,),
        ).fetchall()
    return {r[0] for r in rows}

def ensure_tracked(url: str, name: str, category: str, source: str = "neetcode"):
    """Upsert a bare `problems` row before recording a review, so cards for
    a recommended-but-never-attempted problem (from `catalog`, not yet in
    `problems`) don't violate review_history's FK on first click. No-op if
    already tracked -- never overwrites an existing row's fields."""
    now = datetime.utcnow().isoformat()
    with db() as con:
        con.execute(
            """
            INSERT INTO problems (url, name, category, starred, last_accepted, first_seen, last_seen, source)
            VALUES (?, ?, ?, 0, NULL, ?, ?, ?)
            ON CONFLICT(url) DO NOTHING
            """,
            (url, name, category, now, now, source),
        )

def set_starred(url: str, name: str, category: str, source: str, starred: bool):
    """Star/unstar from the dashboard. Writes the same problems.starred column
    NeetCode's own star populates, so scoring and every query treat both alike.
    ensure_tracked first, since cards can come from the untracked catalog."""
    ensure_tracked(url, name, category, source)
    with db() as con:
        con.execute("UPDATE problems SET starred=? WHERE url=?", (int(starred), url))

def record_review(url: str, result: str, notes: str = ""):
    with db() as con:
        con.execute(
            "INSERT INTO review_history (problem_url, reviewed_at, result, notes) VALUES (?,?,?,?)",
            (url, datetime.utcnow().isoformat(), result, notes),
        )

def problem_history(url: str, n: int = coach.HISTORY_LIMIT) -> list:
    """Most recent reviews of one problem, newest first."""
    with db() as con:
        rows = con.execute(
            "SELECT reviewed_at, result, notes FROM review_history "
            "WHERE problem_url=? ORDER BY id DESC LIMIT ?", (url, n),
        ).fetchall()
    return [{"reviewed_at": r[0], "result": r[1], "notes": r[2]} for r in rows]

def save_coach_note(url: str, diagnosis: str):
    with db() as con:
        con.execute(
            "INSERT INTO coach_notes (problem_url, created_at, diagnosis) VALUES (?,?,?)",
            (url, datetime.utcnow().isoformat(), diagnosis),
        )

def latest_coach_note(url: str) -> Optional[tuple]:
    """(date, diagnosis) of the newest coaching note for a problem, or None."""
    with db() as con:
        row = con.execute(
            "SELECT created_at, diagnosis FROM coach_notes WHERE problem_url=? "
            "ORDER BY id DESC LIMIT 1", (url,),
        ).fetchone()
    return (row[0][:10], row[1]) if row else None

def run_coach(url: str, name: str, category: str, difficulty, result: str, note: str) -> Optional[str]:
    """Diagnose a Hint/Failed attempt and store the result. Returns an error
    message to show the user, or None on success. Call after record_review so
    the attempt itself is excluded from the earlier-attempts context."""
    history = problem_history(url, coach.HISTORY_LIMIT + 1)[1:]
    try:
        diagnosis = coach.diagnose(name, category, difficulty, result, note, history)
    except coach.CoachError as e:
        return str(e)
    save_coach_note(url, diagnosis)
    return None

def week_key(d: date) -> str:
    year, week, _ = d.isocalendar()
    return f"{year}-W{week:02d}"

def get_weekly_report(week: str) -> Optional[str]:
    with db() as con:
        row = con.execute("SELECT report FROM weekly_reports WHERE week=?", (week,)).fetchone()
    return row[0] if row else None

def save_weekly_report(week: str, report: str):
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO weekly_reports (week, created_at, report) VALUES (?,?,?)",
            (week, datetime.utcnow().isoformat(), report),
        )

def reviews_since(days: int = 7) -> list:
    """Review attempts from the last `days` days, newest first, with the
    problem's name/category attached."""
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    with db() as con:
        rows = con.execute(
            """
            SELECT h.reviewed_at, h.result, h.notes, p.name, p.category
            FROM review_history h JOIN problems p ON p.url = h.problem_url
            WHERE date(h.reviewed_at, 'localtime') >= ? ORDER BY h.id DESC
            """,
            (cutoff,),
        ).fetchall()
    keys = ("reviewed_at", "result", "notes", "name", "category")
    return [dict(zip(keys, r)) for r in rows]

def recent_history(n: int = 30) -> pd.DataFrame:
    with db() as con:
        return pd.read_sql_query(
            """
            SELECT rh.reviewed_at, p.name, p.category, rh.result, rh.notes
            FROM review_history rh
            JOIN problems p ON p.url = rh.problem_url
            ORDER BY rh.reviewed_at DESC LIMIT ?
            """,
            con,
            params=(n,),
        )

# ── Scheduling ────────────────────────────────────────────────────────────────

def parse_date(val) -> Optional[date]:
    if val is None or (isinstance(val, float)):
        return None
    s = str(val).strip()
    if not s or s == "nan":
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None

# Problems last touched before this are a weaker signal of current skill, so
# their staleness counts for less. Age is uncapped, so a flat bonus for recent
# problems would be swamped by a years-old problem's age term; scaling the age
# term down lets recent work compete.
RECENT_CUTOFF = date(2024, 1, 1)
OLD_AGE_WEIGHT = 0.25

def score_row(row) -> float:
    ref = parse_date(row.get("last_reviewed")) or parse_date(row.get("last_accepted"))
    age = (date.today() - ref).days if ref else 999

    dates = [d for d in (parse_date(row.get("last_reviewed")), parse_date(row.get("last_accepted"))) if d]
    is_recent = bool(dates) and max(dates) >= RECENT_CUTOFF

    s = float(age) * 2.0 * (1.0 if is_recent else OLD_AGE_WEIGHT)

    if row.get("starred"):
        s += 10

    last = row.get("last_result") or ""
    if last == "Failed":
        s += 20
    elif last == "Hint":
        s += 10

    # Single discount for cumulative mastery, independent of whether the
    # most recent review specifically was "Solved" -- previously this was
    # applied twice (once here, once again inside an `elif last == "Solved"`
    # branch), so a problem's discount depended on its last outcome rather
    # than purely on how many times it's been solved. See
    # docs/scheduling-comparison.md / commit history for context.
    s -= min(int(row.get("solved_count", 0)) * 2, 10)
    s += int(row.get("struggle_count", 0)) * 5
    return s

def build_queue(
    df: pd.DataFrame, capacity: int, done: set,
    max_per_cat_frac: float = DEFAULT_MAX_PER_CATEGORY_PCT / 100,
    score_fn=None,
) -> pd.DataFrame:
    # score_fn lets the Tonight tab boost the next interview's likely topics
    # (prep.make_plan_scorer) without changing the normal queue.
    score_fn = score_fn or score_row
    candidates = df[~df["url"].isin(done)].copy()
    if candidates.empty:
        return candidates
    candidates["score"] = candidates.apply(score_fn, axis=1)
    candidates = candidates.sort_values("score", ascending=False)

    # Soft cap, not a hard one: this first pass fills at most max_per_cat
    # slots per category; the backfill pass below fills any remaining
    # capacity uncapped, so a single-category queue is still possible when
    # too few other categories have anything eligible.
    max_per_cat = max(1, round(capacity * max_per_cat_frac))
    selected, cat_counts, in_sel = [], {}, set()

    for _, row in candidates.iterrows():
        cat = row["category"]
        if cat_counts.get(cat, 0) < max_per_cat:
            selected.append(row)
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
            in_sel.add(row["url"])
        if len(selected) >= capacity:
            break

    if len(selected) < capacity:
        for _, row in candidates.iterrows():
            if row["url"] not in in_sel:
                selected.append(row)
                in_sel.add(row["url"])
            if len(selected) >= capacity:
                break

    return pd.DataFrame(selected) if selected else pd.DataFrame(columns=candidates.columns)

# ── Recommendations ──────────────────────────────────────────────────────────

MIN_ATTEMPTS_FOR_WEAKNESS = 3  # below this, one bad problem would brand a whole category "weak"
DIFFICULTY_RANK = {"Easy": 0, "Medium": 1, "Hard": 2}
RECS_PER_CATEGORY = 3

def weak_categories(df: pd.DataFrame) -> pd.DataFrame:
    """Per-category struggle rate among tracked (attempted) problems, most
    struggled-with first. Categories with too few attempts are dropped
    rather than mislabeled "weak" off a single data point, and a category
    with zero recorded struggles is dropped outright -- 0% struggle rate
    isn't "weak," it's just not what this function is for."""
    attempted = df[(df["solved_count"] > 0) | (df["struggle_count"] > 0)]
    if attempted.empty:
        return pd.DataFrame(columns=["category", "attempts", "weakness"])

    grouped = attempted.groupby("category").agg(
        solved=("solved_count", "sum"), struggled=("struggle_count", "sum")
    )
    grouped["attempts"] = grouped["solved"] + grouped["struggled"]
    grouped = grouped[(grouped["attempts"] >= MIN_ATTEMPTS_FOR_WEAKNESS) & (grouped["struggled"] > 0)]
    grouped["weakness"] = grouped["struggled"] / grouped["attempts"]
    return (
        grouped[["attempts", "weakness"]]
        .sort_values("weakness", ascending=False)
        .reset_index()
    )

def recommend_new_problems(
    catalog_df: pd.DataFrame, problems_df: pd.DataFrame, weak_df: pd.DataFrame,
    per_category: int = RECS_PER_CATEGORY,
) -> pd.DataFrame:
    """Untracked catalog problems to try next, prioritizing:
    1. categories with zero tracked attempts (coverage gaps -- no signal
       yet, so likely the biggest blind spot), then
    2. categories in weak_categories(), most struggled-with first.
    Categories in neither list are left out -- this fills gaps, it's not a
    full catalog browser (Browse by Pattern already covers that). Within a
    category, easier difficulties are suggested before harder ones so
    recommendations build up rather than front-loading Hards."""
    out_cols = list(catalog_df.columns) + ["reason"]
    if catalog_df.empty:
        return pd.DataFrame(columns=out_cols)

    untracked = catalog_df[~catalog_df["url"].isin(set(problems_df["url"]))].copy()
    if untracked.empty:
        return pd.DataFrame(columns=out_cols)

    attempted_categories = set(problems_df["category"])
    gap_categories = [c for c in untracked["category"].unique() if c not in attempted_categories]
    weak_order = list(weak_df["category"]) if not weak_df.empty else []
    priority = gap_categories + [c for c in weak_order if c not in gap_categories]
    if not priority:
        return pd.DataFrame(columns=out_cols)

    untracked["_diff_rank"] = untracked["difficulty"].map(DIFFICULTY_RANK).fillna(1)

    selected = []
    for cat in priority:
        picks = untracked[untracked["category"] == cat].sort_values("_diff_rank").head(per_category).copy()
        picks["reason"] = (
            "No attempts tracked yet in this pattern" if cat in gap_categories
            else "One of your weaker patterns by struggle rate"
        )
        selected.append(picks)

    return pd.concat(selected, ignore_index=True).drop(columns="_diff_rank")

PROBLEM_SETS = ["All", "NeetCode 150", "Blind 75"]

def _norm_name(name) -> str:
    """Lowercase alphanumerics only, so 'Best Time to Buy And Sell Stock' (NeetCode)
    matches 'Best Time To Buy And Sell Stock' (title-cased from a LeetCode slug)."""
    return "".join(ch for ch in str(name).lower() if ch.isalnum())

def problem_set_catalog(catalog_df: pd.DataFrame, problem_set: str) -> pd.DataFrame:
    """Catalog rows belonging to a curated list, in curriculum (catalog) order.
    NeetCode 150 is the scraped NeetCode catalog itself; Blind 75 is picked out
    of it by name, with BLIND_75_EXTRAS appended for the problems NeetCode 150
    doesn't carry."""
    if problem_set == "NeetCode 150":
        return catalog_df[catalog_df["source"] == "neetcode"].reset_index(drop=True)
    if problem_set == "Blind 75":
        wanted = {_norm_name(n) for n in BLIND_75}
        picked = catalog_df[catalog_df["name"].map(_norm_name).isin(wanted)]
        have = set(picked["name"].map(_norm_name))
        extras = [
            {"url": url, "name": name, "category": cat, "difficulty": diff, "source": "leetcode"}
            for name, (url, cat, diff) in BLIND_75_EXTRAS.items()
            if _norm_name(name) not in have
        ]
        return pd.concat([picked, pd.DataFrame(extras, columns=catalog_df.columns)], ignore_index=True)
    return catalog_df.reset_index(drop=True)

def hide_reviewed_today(todo: pd.DataFrame, reviewed: set) -> tuple:
    """(visible, hidden_count): drops anything attempted today (Failed, Hint or
    Skip, not just Solved) so it comes back tomorrow, same as Today's Queue
    and Overdue treat reviewed_today()."""
    if todo.empty:
        return todo, 0
    attempted = todo["url"].isin(reviewed)
    return todo[~attempted].reset_index(drop=True), int(attempted.sum())

RANK_POOL = 15

def apply_ranking(todo: pd.DataFrame, ranking: list) -> pd.DataFrame:
    """Reorder `todo` by a stored AI ranking [{"url", "reason"}, ...] and attach
    each reason. Ranked problems that are no longer to-do (solved or attempted
    since) drop out; anything the ranking never saw keeps its list order at the end."""
    if todo.empty or not ranking:
        return todo
    by_url = {r["url"]: r["reason"] for r in ranking}
    order = {r["url"]: i for i, r in enumerate(ranking)}
    out = todo.copy()
    out["reason"] = out["url"].map(by_url).fillna("")
    out["_rank"] = out["url"].map(order).fillna(len(order))
    return out.sort_values("_rank", kind="stable").drop(columns="_rank").reset_index(drop=True)

def ai_rank(todo: pd.DataFrame, set_df: pd.DataFrame, weak_df: pd.DataFrame) -> tuple:
    """(ranking, error): Claude's order for the next RANK_POOL to-do problems,
    as stored-friendly dicts. error is a user-facing message, or None."""
    pool = todo.head(RANK_POOL)
    if pool.empty:
        return [], None
    remaining = todo.groupby("category").size().to_dict()
    totals = set_df.groupby("category").size().to_dict()
    progress = {c: (totals[c] - remaining.get(c, 0), totals[c]) for c in totals}
    candidates = pool[["name", "category", "difficulty"]].to_dict("records")
    weak_rows = weak_df.head(3).to_dict("records") if not weak_df.empty else []
    try:
        ranked = coach.rank_candidates(candidates, weak_rows, progress)
    except coach.CoachError as e:
        return [], str(e)
    urls = list(pool["url"])
    return [{"url": urls[i], "reason": reason} for i, reason in ranked], None

def app_solved_urls() -> set:
    """URLs you explicitly clicked Solved on in this app."""
    with db() as con:
        rows = con.execute("SELECT DISTINCT problem_url FROM review_history WHERE result='Solved'").fetchall()
    return {r[0] for r in rows}

def next_in_set(set_df: pd.DataFrame, problems_df: pd.DataFrame, app_solved: frozenset = frozenset()) -> tuple:
    """(todo, done_count) for a curated list, todo in list order. NeetCode
    problems are done when their checkbox on NeetCode is ticked (catalog.completed,
    refreshed by tracker.py) or you clicked Solved on them here -- but not merely
    because of passive solve history (e.g. LeetCode submissions). Rows from elsewhere
    (e.g. Blind 75's LeetCode-only extras) have no checkbox, so they fall back to
    a recorded solve, matched by URL or normalized name."""
    if set_df.empty:
        return set_df, 0
    solved = problems_df[(problems_df["solved_count"] > 0) | problems_df["last_accepted"].notna()]
    solved_by_history = set_df["url"].isin(set(solved["url"])) | set_df["name"].map(_norm_name).isin(
        {_norm_name(n) for n in solved["name"]}
    )
    checked = set_df["completed"].fillna(0).astype(int) == 1 if "completed" in set_df else False
    is_done = (
        (set_df["source"] == "neetcode") & (checked | set_df["url"].isin(app_solved))
        | (set_df["source"] != "neetcode") & solved_by_history
    )
    return set_df[~is_done].reset_index(drop=True), int(is_done.sum())

# ── UI helpers ────────────────────────────────────────────────────────────────

def show_dataframe(data: pd.DataFrame, **kwargs):
    """st.dataframe wrapper that degrades gracefully on a Streamlit older
    than 1.19 (hide_index) / 1.18 (use_container_width) -- this app has
    been run against a global interpreter's ancient Streamlit shadowing the
    project's own pinned venv (see requirements.txt), which otherwise
    crashes the whole script with a bare TypeError."""
    try:
        st.dataframe(data, **kwargs)
    except TypeError:
        if kwargs.pop("hide_index", False):
            data = data.reset_index(drop=True)
        kwargs.pop("use_container_width", None)
        st.dataframe(data, **kwargs)

# Older Streamlit (e.g. conda base on Python 3.9) lacks some newer arguments
# and widgets. These wrappers try the new form first and fall back, same idea
# as show_dataframe() above.

PICK_PROMPT = "— Search tracked + NeetCode catalog problems —"

def pick_selectbox(container, label, options, prompt: str = PICK_PROMPT):
    """Selectbox that starts empty. Returns None until something is picked."""
    try:
        return container.selectbox(label, options, index=None, placeholder=prompt)
    except TypeError:  # no index=None / placeholder before Streamlit 1.27
        choice = container.selectbox(label, [prompt] + list(options))
        return None if choice == prompt else choice

def toggle(container, label, key):
    # Check the st module, not the container: on old Streamlit, a missing method
    # on a column raises StreamlitAPIException rather than AttributeError.
    if hasattr(st, "toggle"):  # st.toggle is 1.26+
        return container.toggle(label, key=key)
    return container.checkbox(label, key=key)

def show_code(text, language="text"):
    try:
        st.code(text, language=language, wrap_lines=True)
    except TypeError:  # wrap_lines is newer
        st.code(text, language=language)

def bar_chart_h(series):
    try:
        st.bar_chart(series, horizontal=True)
    except TypeError:  # horizontal is newer
        st.bar_chart(series)

def rerun():
    """st.experimental_rerun was removed in newer Streamlit (the pinned 1.63
    doesn't have it), which made the review buttons crash after saving."""
    (getattr(st, "rerun", None) or st.experimental_rerun)()

BADGE_COLOR = {
    "Solved": "#14899B",
    "Hint":   "#E8A33D",
    "Failed": "#E0455F",
    "Skip":   "#8AA3B3",
}

difficulty_badge_html = skitheme.difficulty_badge_html

def render_card(row, key_suffix: str, reason: str = ""):
    url       = row["url"]
    name      = row["name"]
    cat       = row["category"]
    starred   = row.get("starred", 0)
    source    = row.get("source", "neetcode")
    solved    = int(row.get("solved_count",   0))
    struggled = int(row.get("struggle_count", 0))
    last_res  = row.get("last_result")
    last_res  = last_res if isinstance(last_res, str) else ""
    last_rev  = row.get("last_reviewed")
    if not isinstance(last_rev, str) or not last_rev:
        last_rev = row.get("last_accepted")
    last_rev  = str(last_rev)[:10] if isinstance(last_rev, str) and last_rev else "—"

    star = skitheme.star_html() + " " if starred else ""
    color = BADGE_COLOR.get(last_res, "#555")
    badge_html = f'<span class="chip" style="background:{color}">{last_res}</span>' if last_res else ""
    source_html = '<span class="chip" style="background:#0F2A3D">LeetCode</span>' if source == "leetcode" else ""
    diff_html = difficulty_badge_html(row.get("difficulty"))

    with st.container(border=True):
        st.markdown(
            f"**{star}{name}** &nbsp; "
            f'<code>{cat}</code> &nbsp; {diff_html} &nbsp; {badge_html} {source_html}',
            unsafe_allow_html=True,
        )
        if reason:
            st.caption(f"Why this one: {reason}")
        st.caption(f"Last seen: {last_rev} · Solved {solved}× · Struggled {struggled}×")
        coach_note = latest_coach_note(url)
        if coach_note:
            st.info(f"**Coach ({coach_note[0]}):** {coach_note[1]}", icon=":material/school:")
        link_label = "Open on LeetCode ↗" if source == "leetcode" else "Open in NeetCode ↗"
        st.markdown(f"[{link_label}]({url})")

        with st.form(key=f"form_{key_suffix}_{url}"):
            notes = st.text_input("Notes", placeholder="What tripped you up? (optional)")
            c1, c2, c3, c4, c5 = st.columns(5)
            solved_btn = c1.form_submit_button("Solved", icon=":material/check_circle:")
            hint_btn   = c2.form_submit_button("Hint", icon=":material/lightbulb:")
            failed_btn = c3.form_submit_button("Failed", icon=":material/cancel:")
            skip_btn   = c4.form_submit_button("Skip", icon=":material/skip_next:")
            star_btn   = c5.form_submit_button("Unstar" if starred else "Star", icon=":material/star:" if starred else ":material/star_outline:")

    if star_btn:
        set_starred(url, name, cat, source, not starred)
        st.rerun()

    if solved_btn or hint_btn or failed_btn or skip_btn:
        # Cards can come from `catalog` (a recommended problem never before
        # tracked) as well as `problems` -- ensure_tracked is a no-op for
        # anything already tracked, so this is safe unconditionally.
        ensure_tracked(url, name, cat, source)
    if solved_btn:
        record_review(url, "Solved", notes)
        st.rerun()
    for clicked, result in ((hint_btn, "Hint"), (failed_btn, "Failed")):
        if clicked:
            record_review(url, result, notes)
            # The note is the signal worth sending; skip the API call without one.
            if notes.strip():
                with st.spinner("Coach is reviewing your attempt…"):
                    err = run_coach(url, name, cat, row.get("difficulty"), result, notes)
                if err:
                    st.session_state["coach_error"] = err
            st.rerun()
    if skip_btn:
        record_review(url, "Skip", notes)
        st.rerun()

# ── Interview prep tabs (data logic lives in prep.py / coach.py) ─────────────

OTHER_PROBLEM = "— Not in the list (enter below) —"

def _interview_label(row) -> str:
    d = prep.days_until(row["scheduled_at"])
    when = "today" if d == 0 else ("tomorrow" if d == 1 else f"in {d} days")
    return f"{row['title']} — {str(row['scheduled_at'])[:16].replace('T', ' ')} ({when})"

def _s(v) -> str:
    """Text value of a DataFrame cell; NULL comes back from pandas as NaN/None."""
    return v if isinstance(v, str) else ""

def _ago(created: str) -> str:
    d = (date.today() - datetime.fromisoformat(str(created)[:19]).date()).days
    return "today" if d == 0 else ("yesterday" if d == 1 else f"{d} days ago")

def render_drill_card(item, key_suffix: str):
    """A coach suggestion with no NeetCode/LeetCode link: the task written out
    in full, with a time estimate, so it can be done cold."""
    kind_chip = ('<span class="chip" style="background:var(--pink)">Drill</span>' if item["kind"] == "drill"
                 else '<span class="chip" style="background:var(--teal)">Problem</span>')
    mins = f'<span class="chip drill-time">about {int(item["minutes"])} min</span>' if pd.notna(item["minutes"]) else ""
    cat = f'<code>{_s(item["category"])}</code>' if _s(item["category"]) else ""
    src = (f'Coach pick after <b>{_s(item["from_problem"])}</b> · {_ago(item["created_at"])}'
           if _s(item["from_problem"]) else f"Coach pick · {_ago(item['created_at'])}")
    desc = _s(item["description"]).strip().replace("\n", "<br>")
    with st.container(border=True):
        st.markdown(
            f'<div class="drill-card"><div class="drill-head"><span class="drill-title">{item["title"]}</span>'
            f' {kind_chip} {mins} {cat}</div>'
            + (f'<div class="drill-desc">{desc}</div>' if desc else "")
            + f'<div class="drill-src">{src}</div></div>',
            unsafe_allow_html=True,
        )
        c1, c2, _ = st.columns([1, 1, 6])
        if c1.button("Done", key=f"nu_done_{key_suffix}_{item['id']}", icon=":material/check_circle:"):
            with db() as con:
                prep.set_next_up_status(con, int(item["id"]), "done")
            rerun()
        if c2.button("Not now", key=f"nu_dismiss_{key_suffix}_{item['id']}", icon=":material/close:"):
            with db() as con:
                prep.set_next_up_status(con, int(item["id"]), "dismissed")
            rerun()

def render_next_up(key_suffix: str, show_empty: bool = False):
    """Coach suggestions: linked problems as normal review cards (Solved/Hint/
    Failed/Skip completes them), everything else as drill cards."""
    with db() as con:
        items = prep.load_next_up(con)
    if items.empty:
        if show_empty:
            st.caption("Nothing yet. Coach suggestions from the Practice Log land here.")
        return
    st.subheader(":material/assignment: Next up from the coach")
    total = int(items["minutes"].fillna(0).sum())
    st.caption(f"{len(items)} item{'s' if len(items) != 1 else ''} · about {total} min in all")
    for _, item in items.iterrows():
        url = _s(item["problem_url"])
        if url:
            row = {"url": url, "name": item["title"], "category": _s(item["category"]),
                   "difficulty": item["difficulty"],
                   "source": "leetcode" if "leetcode.com" in url else "neetcode"}
            why = f"Coach pick after {_s(item['from_problem'])}" if _s(item["from_problem"]) else "Coach pick"
            if pd.notna(item["minutes"]):
                why += f" · about {int(item['minutes'])} min"
            if _s(item["description"]):
                why += f" · {_s(item['description'])}"
            render_card(row, f"nu{key_suffix}", reason=why)
        else:
            render_drill_card(item, key_suffix)

def render_tonight(df: pd.DataFrame, done: set):
    with db() as con:
        upcoming = prep.upcoming_interviews(con)
        recent   = prep.load_attempts(con, days=prep.GAP_WINDOW_DAYS)
    interview, focus = prep.focus_topics(upcoming)

    # 1. What tonight is for
    if not upcoming.empty:
        nxt = upcoming.iloc[0]
        st.subheader(f":material/event: Next: {_interview_label(nxt)}")
        if focus:
            st.caption("Tonight's queue is weighted toward: " + ", ".join(focus))
        else:
            st.caption("Add likely topics to this interview in the Interviews tab to steer tonight's queue.")
    else:
        st.info("No upcoming interviews. Add one in the Interviews tab and the plan will weight its topics.")

    # 2. Habits to practice, from the gaps you've been tagging
    gaps = prep.gap_counts(recent)
    st.subheader(":material/target: Habits to practice tonight")
    if gaps.empty:
        st.caption("No gap tags in the last two weeks yet. Log attempts in Practice Log (or let the coach tag them).")
    for tag, cnt, drill in prep.top_drills(gaps):
        st.markdown(f"**{tag}** · tagged {cnt}× in the last 2 weeks  \n{drill}")

    # 3. Recent takeaways, so last night's lesson is the first thing you see
    takeaways = recent[recent["takeaway"].fillna("") != ""].head(3)
    if not takeaways.empty:
        st.subheader(":material/sticky_note_2: Recent takeaways")
        for _, a in takeaways.iterrows():
            st.markdown(f"- **{a['problem_name']}**: {a['takeaway']}")

    # 4. Tonight's system design step (from the active plan)
    with db() as con:
        plan = design.active_plan(con)
        status = design.plan_status(con, plan)
    cur = status["current"]
    if cur is not None:
        step = plan["steps"][cur]
        tonight = "date" in step and date.fromisoformat(step["date"]) == date.today()
        mins = f" · about {step['minutes']} min" if step.get("minutes") else ""
        st.subheader(":material/architecture: System design " + ("tonight" if tonight else "next"))
        st.markdown(f"**{step['title']}**{mins}  \n" + (step.get("focus") or "")
                    + "  \nOpen the **System Design** tab to work through it.")
        if status["behind"]:
            st.caption(f"{len(status['behind'])} earlier design step(s) still open.")

    # 5. What the coach queued up
    render_next_up("t")

    # 6. Fresh problems in the interview's topics
    if focus:
        st.subheader(":material/flag: New problems for the interview topics")
        fresh = prep.new_focus_problems(load_catalog(), df, focus)
        if fresh.empty:
            st.caption("No untried catalog problems in those topics (or catalog not scraped yet).")
        for _, row in fresh.iterrows():
            render_card(row, "tn", reason=f"Untried {row['category']} problem")

    # 7. Spaced-repetition reviews, boosted toward the focus topics
    st.subheader(":material/downhill_skiing: Reviews")
    capacity = st.select_slider("How many reviews tonight", options=CAPACITY_OPTIONS, value=3, key="tonight_cap")
    queue = build_queue(df, capacity, done, score_fn=prep.make_plan_scorer(score_row, focus))
    if queue.empty:
        st.success("Nothing due for review.")
    for _, row in queue.iterrows():
        reason = "Interview topic" if row["category"] in focus else ""
        render_card(row, "tr", reason=reason)

def _problem_options(df: pd.DataFrame) -> dict:
    """label -> (url, name, category, source) across tracked + catalog problems."""
    cat = load_catalog()
    both = pd.concat([df[["url", "name", "category", "source"]],
                      cat[["url", "name", "category", "source"]]], ignore_index=True)
    both = both.drop_duplicates("url").sort_values("name")
    return {f"{r['name']} · {r['category']}": (r["url"], r["name"], r["category"], r["source"])
            for _, r in both.iterrows()}

def render_log_form(df: pd.DataFrame, upcoming: pd.DataFrame):
    options = _problem_options(df)
    categories = sorted(set(prep.DEFAULT_CATEGORIES) | set(df["category"].dropna()))
    iv_labels = {"(none)": None}
    iv_labels.update({_interview_label(r): int(r["id"]) for _, r in upcoming.iterrows()})

    with st.form("log_attempt", clear_on_submit=True):
        pick = pick_selectbox(st, "Problem", [OTHER_PROBLEM] + list(options))
        c1, c2, c3 = st.columns(3)
        other_name = c1.text_input("…or problem name", placeholder="e.g. Find the Winner of the Circular Game")
        other_url  = c2.text_input("…and link (optional)", placeholder="https://leetcode.com/problems/…")
        other_cat  = c3.selectbox("…and pattern", [""] + categories)

        c1, c2, c3, c4 = st.columns(4)
        outcome = c1.selectbox("Outcome", prep.OUTCOMES)
        minutes = c2.number_input("Minutes", min_value=0, max_value=300, value=25, step=5)
        hints   = c3.number_input("Hints used", min_value=0, max_value=20, value=0)
        iv      = c4.selectbox("For interview", list(iv_labels))

        approach = st.text_area("Approach (what you planned before coding)", height=80)
        bugs     = st.text_area("Bugs you hit", height=68, placeholder="off-by-one in the wraparound, forgot empty input…")
        code     = st.text_area("Code (optional, helps the coach)", height=150)
        notes    = st.text_input("Notes")
        tags     = st.multiselect("Gap tags (the coach can add more)", prep.GAP_TAGS)
        takeaway = st.text_input("Takeaway (one line for future you)")
        submitted = st.form_submit_button("Save attempt")

    if not submitted:
        return
    if pick and pick != OTHER_PROBLEM:
        url, name, category, source = options[pick]
    else:
        url, name, category, source = other_url.strip() or None, other_name.strip(), other_cat, (
            "leetcode" if "leetcode.com" in other_url else "neetcode")
    if not name:
        st.error("Pick a problem or type its name.")
        return
    with db() as con:
        prep.log_attempt(con, name, outcome, problem_url=url, category=category or "",
                         minutes=int(minutes), hints=int(hints), approach=approach, bugs=bugs,
                         code=code, notes=notes, gap_tags=tags, takeaway=takeaway,
                         interview_id=iv_labels[iv], source=source)
    st.success(f"Saved {name}.")
    rerun()

def render_attempt(a, recent_gaps: dict, next_iv: dict):
    clean = "✅" if a["outcome"] == "Solved" and not a["hints"] else {"Solved": "🟢", "Hint": "💡", "Failed": "❌"}.get(a["outcome"], "")
    mins = f"{int(a['minutes'])} min" if pd.notna(a["minutes"]) else "—"
    with st.expander(f"{clean} {a['problem_name']} · {str(a['attempted_at'])[:10]} · {mins} · {a['hints']} hints"):
        for label, key in [("Approach", "approach"), ("Bugs", "bugs"), ("Notes", "notes")]:
            if a[key]:
                st.markdown(f"**{label}:** {a[key]}")
        if a["code"]:
            st.code(a["code"], language="python")
        if a["gap_tags"]:
            st.markdown("**Gaps:** " + " · ".join(f"`{t}`" for t in prep.split_tags(a["gap_tags"])))
        if a["takeaway"]:
            st.markdown(f"**Takeaway:** {a['takeaway']}")
        if a["coach_feedback"]:
            st.markdown("**Coach:**")
            st.write(a["coach_feedback"])

        # pandas gives NaN for NULL columns; the coach prompt expects None.
        attempt = {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in a.to_dict().items()}
        c1, c2 = st.columns(2)
        if c1.button("Coach this attempt", key=f"coach_{a['id']}", icon=":material/school:"):
            with st.spinner("Coach is reviewing your attempt…"):
                try:
                    r = practice_coach.review(attempt, recent_gaps, next_iv)
                except coach.CoachError as e:  # same handling as the review-card coach
                    st.error(f"Coach unavailable: {e}")
                else:
                    with db() as con:
                        prep.save_coaching(con, int(a["id"]), practice_coach.format_feedback(r),
                                           r["gap_tags"], r["takeaway"] or a["takeaway"],
                                               next_drill=r["next_drill"])
                    rerun()
        show_export = toggle(c2, "Export for Claude chat", key=f"exp_{a['id']}")
        if show_export:
            st.caption("Copy this into Claude, then paste the JSON reply below.")
            show_code(practice_coach.build_prompt(attempt, recent_gaps, next_iv))
            reply = st.text_area("Paste Claude's reply", key=f"reply_{a['id']}", height=120)
            if st.button("Save reply", key=f"save_reply_{a['id']}") and reply.strip():
                try:
                    r = practice_coach.parse_reply(reply)
                except ValueError as e:
                    st.error(str(e))
                else:
                    with db() as con:
                        prep.save_coaching(con, int(a["id"]), practice_coach.format_feedback(r),
                                           r["gap_tags"], r["takeaway"] or a["takeaway"],
                                               next_drill=r["next_drill"])
                    rerun()

def render_practice_log(df: pd.DataFrame):
    with db() as con:
        upcoming = prep.upcoming_interviews(con)
        attempts = prep.load_attempts(con)
    recent = attempts[attempts["attempted_at"] >= (datetime.now() - timedelta(days=prep.GAP_WINDOW_DAYS)).isoformat()]
    recent_gaps = prep.gap_counts(recent).to_dict()
    _, focus = prep.focus_topics(upcoming)
    next_iv = upcoming.iloc[0].to_dict() if not upcoming.empty else None

    st.subheader(":material/edit_note: Log an attempt")
    render_log_form(df, upcoming)

    if attempts.empty:
        st.info("No attempts logged yet.")
        return

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Practice nights")
        show_dataframe(prep.session_summary(attempts).head(14), use_container_width=True, hide_index=True)
    with c2:
        st.subheader("Gaps, last 2 weeks")
        if recent_gaps:
            bar_chart_h(pd.Series(recent_gaps, name="times tagged"))
        else:
            st.caption("No gap tags yet.")

    st.subheader("Attempts")
    for _, a in attempts.head(30).iterrows():
        render_attempt(a, recent_gaps, next_iv)

def render_interviews(df: pd.DataFrame):
    categories = sorted(set(prep.DEFAULT_CATEGORIES) | set(df["category"].dropna()))
    with db() as con:
        upcoming = prep.upcoming_interviews(con)
        everything = prep.all_interviews(con)

    st.subheader("Upcoming")
    if upcoming.empty:
        st.info("Nothing scheduled.")
    for _, iv in upcoming.iterrows():
        with st.expander(_interview_label(iv), expanded=prep.days_until(iv["scheduled_at"]) <= 21):
            with st.form(f"iv_{iv['id']}"):
                c1, c2, c3 = st.columns(3)
                company = c1.text_input("Company", iv["company"])
                rnd     = c2.text_input("Round", iv["round"], placeholder="tech screen / onsite / system design")
                fmt     = c3.text_input("Format", iv["format"], placeholder="45 min, CoderPad, 1 medium")
                current = [t for t in prep.split_tags(iv["likely_topics"]) if t in categories]
                topics  = st.multiselect("Likely topics (steers Tonight's plan)", categories, default=current)
                notes   = st.text_area("Notes", iv["notes"], height=80)
                c1, c2, c3 = st.columns(3)
                save = c1.form_submit_button("Save")
                mark_done = c2.form_submit_button("Mark done")
                cancel = c3.form_submit_button("Cancelled")
            if save or mark_done or cancel:
                fields = dict(company=company, round=rnd, format=fmt, likely_topics=topics, notes=notes)
                if mark_done:
                    fields["status"] = "done"
                if cancel:
                    fields["status"] = "cancelled"
                with db() as con:
                    prep.update_interview(con, int(iv["id"]), **fields)
                rerun()

    st.subheader(":material/add: Add an interview")
    with st.form("add_iv", clear_on_submit=True):
        c1, c2 = st.columns(2)
        title   = c1.text_input("Title", placeholder="Voleon technical screen")
        company = c2.text_input("Company")
        c1, c2, c3 = st.columns(3)
        day  = c1.date_input("Date", value=date.today() + timedelta(days=7))
        tm   = c2.time_input("Time", value=datetime.strptime("10:00", "%H:%M").time())
        rnd  = c3.text_input("Round")
        topics = st.multiselect("Likely topics", categories)
        if st.form_submit_button("Add") and title.strip():
            with db() as con:
                prep.add_interview(con, title, datetime.combine(day, tm).isoformat(),
                                   company=company, round=rnd, likely_topics=topics)
            rerun()

    st.subheader(":material/calendar_month: Import from Google Calendar")
    st.caption("Uses your calendar's secret iCal address (Google Calendar → Settings → your calendar → "
               "Integrate calendar). Imports events with words like interview, screen or onsite in the title.")
    url = st.text_input("iCal URL", value=os.environ.get("PREP_CALENDAR_ICS_URL", ""), type="password")
    if st.button("Import") and url:
        try:
            with db() as con:
                added, updated = calendar_ics.sync_from_url(con, url)
        except Exception as e:
            st.error(f"Import failed: {e}")
        else:
            st.success(f"{added} added, {updated} updated.")

    past = everything[~everything["id"].isin(upcoming["id"])]
    if not past.empty:
        st.subheader("Past and cancelled")
        show_dataframe(past[["scheduled_at", "title", "company", "round", "status"]],
                       use_container_width=True, hide_index=True)


# ── System design tab (logic in design.py / design_coach.py) ─────────────────

def _design_link(kind: str, slug: str, label: str = "") -> str:
    return f"[{label or design.item_title(kind, slug)}]({design.item_url(kind, slug)})"

KIND_LABEL = {"pattern": "Pattern", "question": "Question", "deep_dive": "Deep dive",
              "cheat_sheet": "Cheat sheet", "company": "Company guide"}

def render_plan_step(con, plan: dict, idx: int, status: dict, key: str, heading: str = ""):
    """One roadmap step: items with checkboxes (questions tick themselves when
    you log a session), the step's focus, and its "done when" check."""
    step = plan["steps"][idx]
    done = status["done"]
    with st.container(border=True):
        when = ""
        if "date" in step:
            d = date.fromisoformat(step["date"])
            when = f"{d.strftime('%a %b')} {d.day} · "
        mins = f"about {step['minutes']} min" if step.get("minutes") else ""
        st.markdown(f"**{heading}{step['title']}**  \n<span style='color:#6B8796'>{when}{mins}</span>",
                    unsafe_allow_html=True)
        if step.get("focus"):
            st.write(step["focus"])
        for it in step["items"]:
            k = design.item_key(it)
            label = f"{KIND_LABEL[it['kind']]}: {_design_link(it['kind'], it['slug'])}"
            if it["kind"] == "question":
                tick = "✅" if k in done else "⬜"
                st.markdown(f"{tick} {label}  \n<span style='color:#6B8796;font-size:.85rem'>"
                            "Ticks itself when you log a session. Open the walkthrough after your timed attempt.</span>",
                            unsafe_allow_html=True)
            else:
                c1, c2 = st.columns([0.06, 0.94])
                new = c1.checkbox(" ", value=k in done, key=f"{key}_{plan['slug']}_{k}", label_visibility="collapsed")
                c2.markdown(label)
                if new != (k in done):
                    design.set_item_done(con, plan["slug"], k, new)
                    rerun()
        if step.get("done_when"):
            st.caption(f"Done when: {step['done_when']}")
        if not step["items"] and step.get("minutes"):
            flag = f"step:{idx}" in done
            if st.checkbox("Mark this step done", value=flag, key=f"{key}_{plan['slug']}_step{idx}") != flag:
                design.set_item_done(con, plan["slug"], f"step:{idx}", not flag)
                rerun()

def render_design_question_card(slug: str, why: str, key: str, dismiss_id: Optional[int] = None):
    q = design.load_content()["questions"][slug]
    diff = difficulty_badge_html(q.get("difficulty")) if q.get("difficulty") else ""
    pats = " ".join(f"<code>{design.item_title('pattern', p)}</code>" for p in q["patterns"][:5])
    with st.container(border=True):
        st.markdown(f"**{q['title']}** &nbsp; {diff} &nbsp; "
                    f"<span class='chip drill-time'>about {design.SESSION_MINUTES} min</span>",
                    unsafe_allow_html=True)
        st.write(q["summary"])
        if why:
            st.caption(f"Why this one: {why}")
        if pats:
            st.markdown(f"<span style='font-size:.85rem'>Patterns it tests: {pats}</span>", unsafe_allow_html=True)
        st.markdown(f"[Walkthrough ↗]({design.item_url('question', slug)}) "
                    "<span style='color:#6B8796;font-size:.85rem'>(open after your timed attempt)</span>",
                    unsafe_allow_html=True)
        if dismiss_id is not None:
            c1, _ = st.columns([1, 6])
            if c1.button("Not now", key=f"dnu_dismiss_{dismiss_id}", icon=":material/close:"):
                with db() as con:
                    prep.set_next_up_status(con, dismiss_id, "dismissed")
                rerun()

def render_design_next_up():
    with db() as con:
        items = prep.load_next_up(con, track="design")
    st.subheader(":material/assignment: Next up from the coach")
    if items.empty:
        st.caption("Nothing yet. Coach suggestions from your design sessions land here.")
        return
    total = int(items["minutes"].fillna(0).sum())
    st.caption(f"{len(items)} item{'s' if len(items) != 1 else ''} · about {total} min in all")
    for _, item in items.iterrows():
        url = _s(item["problem_url"])
        slug = url.rsplit("/", 1)[-1][:-3] if url.endswith(".md") else ""
        if slug in design.load_content()["questions"]:
            why = f"Coach pick after {_s(item['from_problem'])}" if _s(item["from_problem"]) else "Coach pick"
            if _s(item["description"]):
                why += f" · {_s(item['description'])}"
            render_design_question_card(slug, why, f"dnu{item['id']}", dismiss_id=int(item["id"]))
        else:
            render_drill_card(item, "d")

def render_design_log_form(upcoming: pd.DataFrame):
    content = design.load_content()
    q_opts = {v["title"]: k for k, v in sorted(content["questions"].items(), key=lambda kv: kv[1]["title"])}
    p_opts = {v["title"]: k for k, v in sorted(content["patterns"].items(), key=lambda kv: kv[1]["title"])}
    iv_labels = {"(none)": None}
    iv_labels.update({_interview_label(r): int(r["id"]) for _, r in upcoming.iterrows()})
    score_opts = ["not reached", "1 missed", "2 partial", "3 solid", "4 strong"]

    with st.form("log_design", clear_on_submit=True):
        pick = pick_selectbox(st, "Question", list(q_opts), prompt="— Search the 59 Grokking questions —")
        c1, c2, c3, c4 = st.columns(4)
        other = c1.text_input("…or a prompt not in the catalog", placeholder="Market data pipeline for researchers")
        kind = c2.selectbox("Format", design.SESSION_KINDS)
        minutes = c3.number_input("Minutes", min_value=0, max_value=180, value=45, step=5)
        iv = c4.selectbox("For interview", list(iv_labels), key="design_iv")
        st.markdown("**Self-score each framework step**")
        cols = st.columns(4)
        scores = {}
        for i, f in enumerate(design.framework()):
            choice = cols[i % 4].selectbox(f"{f['step']}. {f['name']} ({f['minutes']} min)", score_opts,
                                           index=0, key=f"ds_{f['step']}")
            scores[f["step"]] = None if choice == "not reached" else int(choice[0])
        c1, c2 = st.columns(2)
        used = c1.multiselect("Patterns you used", list(p_opts))
        missed_p = c2.multiselect("Patterns the walkthrough used that you didn't", list(p_opts))
        missed = st.text_area("What you missed (after reading the walkthrough)", height=80)
        c1, c2 = st.columns(2)
        diagram = c1.text_input("Diagram link (Excalidraw etc.)")
        tags = c2.multiselect("Gap tags (the coach can add more)", design.DESIGN_GAP_TAGS)
        notes = st.text_input("Notes")
        takeaway = st.text_input("Takeaway (one line for future you)")
        submitted = st.form_submit_button("Save session")
    if not submitted:
        return
    title = other.strip() or (pick or "")
    if not title:
        st.error("Pick a question or type the prompt.")
        return
    with db() as con:
        design.log_session(con, title=title, question=q_opts.get(title, "") if not other.strip() else "",
                           kind=kind, minutes=int(minutes), scores=scores,
                           patterns_used=[p_opts[p] for p in used], patterns_missed=[p_opts[p] for p in missed_p],
                           missed=missed, notes=notes, diagram_url=diagram, gap_tags=tags, takeaway=takeaway,
                           interview_id=iv_labels[iv])
    st.success(f"Saved {title}.")
    rerun()

def render_design_session(sess, ctx: dict):
    avg = design.session_average(sess)
    avg_txt = f"{avg:.1f}/4" if avg is not None else "no scores"
    with st.expander(f"{sess['title']} · {str(sess['session_at'])[:10]} · {sess['kind']} · {avg_txt}"):
        rows = []
        for f in design.framework():
            val = sess[f"s{f['step']}"]
            label = design.SCORE_LABELS.get(int(val), "") if pd.notna(val) else "not reached"
            rows.append(f"{f['step']}. {f['name']}: **{label}**")
        st.markdown("  \n".join(rows))
        for label, col in [("Patterns used", "patterns_used"), ("Patterns missed", "patterns_missed")]:
            if _s(sess[col]):
                st.markdown(f"**{label}:** " + ", ".join(design.item_title("pattern", p) for p in sess[col].split(",") if p))
        for label, col in [("What you missed", "missed"), ("Notes", "notes")]:
            if _s(sess[col]):
                st.markdown(f"**{label}:** {sess[col]}")
        if _s(sess["diagram_url"]):
            st.markdown(f"[Diagram ↗]({sess['diagram_url']})")
        if _s(sess["gap_tags"]):
            st.markdown("**Gaps:** " + " · ".join(f"`{t}`" for t in prep.split_tags(sess["gap_tags"])))
        if _s(sess["takeaway"]):
            st.markdown(f"**Takeaway:** {sess['takeaway']}")
        if _s(sess["coach_feedback"]):
            st.markdown("**Coach:**")
            st.write(sess["coach_feedback"])

        data = {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in sess.to_dict().items()}
        args = (ctx["steps"], ctx["missed"], ctx["plan_next"], ctx["company"])

        def save(r):
            with db() as con:
                design.save_design_coaching(con, int(sess["id"]), design_coach.format_feedback(r),
                                            r["gap_tags"], r["takeaway"] or _s(sess["takeaway"]), r["next_drill"])
            rerun()

        c1, c2 = st.columns(2)
        if c1.button("Coach this session", key=f"dcoach_{sess['id']}", icon=":material/school:"):
            with st.spinner("Coach is reviewing your design…"):
                try:
                    r = design_coach.review(data, *args)
                except coach.CoachError as e:
                    st.error(f"Coach unavailable: {e}")
                else:
                    save(r)
        if toggle(c2, "Export for Claude chat", key=f"dexp_{sess['id']}"):
            st.caption("Copy this into Claude, then paste the JSON reply below.")
            show_code(design_coach.build_prompt(data, *args))
            reply = st.text_area("Paste Claude's reply", key=f"dreply_{sess['id']}", height=120)
            if st.button("Save reply", key=f"dsave_{sess['id']}") and reply.strip():
                try:
                    r = design_coach.parse_reply(reply)
                except ValueError as e:
                    st.error(str(e))
                else:
                    save(r)

def render_system_design():
    content = design.load_content()
    with db() as con:
        design.init_design_tables(con)
        plans = design.all_plans()
        plan = design.active_plan(con)
        upcoming = prep.upcoming_interviews(con)
        sessions = design.load_sessions(con)
        status = design.plan_status(con, plan)

    # 1. Plan picker and progress
    c1, c2 = st.columns([2, 1])
    labels = {p["title"]: p["slug"] for p in plans}
    chosen = c1.selectbox("Study plan", list(labels), index=list(labels.values()).index(plan["slug"]))
    if labels[chosen] != plan["slug"]:
        with db() as con:
            design.set_setting(con, "active_plan", labels[chosen])
        rerun()
    c2.metric("Plan progress", f"{status['completed']} / {status['total']} steps")
    st.caption(plan["summary"])

    # 2. Tonight's step, plus anything earlier still open
    company = ""
    nxt = upcoming.iloc[0] if not upcoming.empty else None
    if nxt is not None:
        company = _s(nxt["company"]) or _s(nxt["title"])
    with db() as con:
        if status["current"] is not None:
            is_today = "date" in plan["steps"][status["current"]] and \
                date.fromisoformat(plan["steps"][status["current"]]["date"]) == date.today()
            st.subheader(":material/nightlight: " + ("Tonight's step" if is_today else "Next step"))
            render_plan_step(con, plan, status["current"], status, "cur")
        else:
            st.success("Plan complete.", icon=":material/flag:")
        if status["behind"]:
            with st.expander(f"{len(status['behind'])} earlier step{'s' if len(status['behind']) != 1 else ''} not done yet"):
                for i in status["behind"]:
                    render_plan_step(con, plan, i, status, "behind")

    # 3. Coach picks and suggestions
    render_design_next_up()
    st.subheader(":material/flag: Suggested questions")
    with db() as con:
        queued = {u.rsplit("/", 1)[-1][:-3] for u in prep.load_next_up(con, track="design")["problem_url"].dropna()}
        picks = design.suggest_questions(con, sessions, plan, company, exclude=queued)
    if not picks:
        st.caption("No suggestions yet.")
    for slug, why in picks:
        render_design_question_card(slug, why, "sug")
    pages = design.company_pages(company)
    if pages:
        with st.expander(f"What firms like {company} ask in system design rounds"):
            for page in pages:
                c = content["companies"][page]
                if c["signature"]:
                    st.markdown(f"**{_design_link('company', page, c['title'])}**  \n"
                                + "  \n".join(f"- {sig}" for sig in c["signature"][:4]))

    # 4. Log a session
    st.subheader(":material/edit_note: Log a session")
    render_design_log_form(upcoming)

    # 5. Rubric and history
    if not sessions.empty:
        recent = sessions[sessions["session_at"] >= (datetime.now() - timedelta(days=30)).isoformat()]
        steps = design.step_averages(recent if not recent.empty else sessions)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Framework scores, last 30 days")
            for f in design.framework():
                avg = steps[f["name"]]
                if pd.notna(avg):
                    st.progress(min(avg / 4, 1.0), text=f"{f['step']}. {f['name']}: {avg:.1f}/4")
                else:
                    st.caption(f"{f['step']}. {f['name']}: not scored yet")
        with c2:
            st.subheader("Weakest steps")
            weak = design.weakest_steps(recent if not recent.empty else sessions)
            if weak:
                for name, avg in weak:
                    st.markdown(f"**{name}**: {avg}/4")
            else:
                st.caption("Nothing under 3.5. Nice.")
            missed = design.missed_patterns(sessions.head(20))
            if missed:
                st.markdown("**Patterns missed most:** " + ", ".join(
                    f"{design.item_title('pattern', p)} ({n})" for p, n in list(missed.items())[:4]))
        plan_next = [s["title"] for i, s in enumerate(plan["steps"]) if not status["flags"][i]][:4]
        ctx = {"steps": steps.dropna().round(2).to_dict(), "missed": design.missed_patterns(sessions.head(20)),
               "plan_next": plan_next, "company": company}
        st.subheader("Sessions")
        for _, sess in sessions.head(30).iterrows():
            render_design_session(sess, ctx)

    # 6. The whole plan
    with st.expander("Whole plan"):
        with db() as con:
            for i, s in enumerate(plan["steps"]):
                mark = "✅" if status["flags"][i] else "⬜"
                when = f"{s['date'][5:]} · " if "date" in s else ""
                st.markdown(f"{mark} {when}{s['title']}")
    st.caption(f"{content['source']['attribution']} [Source]({content['source']['repo']}). "
               + (plan.get("adapted_from", "") if plan.get("custom") else ""))


# ── This Week tab (logic in schedule.py) ──────────────────────────────────────

def _hrs(minutes: int) -> str:
    if not minutes:
        return "rest"
    h, m = divmod(int(minutes), 60)
    return f"{h} hr {m} min" if h and m else (f"{h} hr" if h else f"{m} min")

def _week_block(kind: str, title: str, meta: str, done: bool, css: str = "") -> str:
    check = '<span class="wk-check">✓</span>' if done else ""
    import html as _h
    return (f'<div class="wk-block {css}{" done" if done else ""}">{check}<div class="wk-kind">{kind}</div>'
            f'<div class="wk-title">{_h.escape(title)}</div><div class="wk-meta">{_h.escape(meta)}</div></div>')

def week_calendar_html(rows: list) -> str:
    """The 7-day grid as one HTML string (no blank lines, so markdown leaves it alone)."""
    cards = []
    for r in rows:
        d = r["date"]
        cls = "wk-day" + (" today" if r["is_today"] else "") + (" past" if r["is_past"] else "")
        parts = [f'<div class="{cls}">', f'<div class="wk-dow">{d.strftime("%a")}</div>',
                 f'<div class="wk-num">{d.day}</div>']
        if r["is_today"]:
            parts.append('<span class="wk-today">TODAY</span>')
        for title, at in r["interviews"]:
            parts.append(_week_block("⭐ Interview", title, at, False, "event"))
        c = r["coding"]
        if c and not c.get("event"):
            n = c.get("problems", 0)
            logged = r["counts"]["attempts"] + r["counts"]["reviews"]
            meta = (f"{n} problem{'s' if n != 1 else ''}" if n else "reviews") + f" · {_hrs(c['minutes'])}"
            if (r["is_today"] or r["is_past"]) and logged:
                meta += f" · {logged} logged"
            parts.append(_week_block("⛷ Coding" + (" · mock" if c.get("mock") else ""), c["focus"], meta,
                                     r["coding_done"]))
        dstep = r["design"]
        if dstep and dstep.get("minutes"):
            parts.append(_week_block("🏔 System design", dstep["title"], _hrs(dstep["minutes"]),
                                     r["design_done"], "design"))
        k = r["counts"]
        if not c and (k["attempts"] or k["reviews"]):  # practice on a day with no plan
            n = k["attempts"] + k["reviews"]
            parts.append(_week_block("⛷ Coding", f"{n} problem{'s' if n != 1 else ''} logged", "off-plan", True))
        if not dstep and k["design_sessions"]:
            parts.append(_week_block("🏔 System design", f"{k['design_sessions']} session(s) logged", "off-plan",
                                     True, "design"))
        if not (c or dstep or r["interviews"] or k["attempts"] or k["reviews"] or k["design_sessions"]):
            parts.append('<div class="wk-rest">Nothing planned. Rest day ❄</div>')
        if r["minutes"]:
            parts.append(f'<div class="wk-foot">≈ {_hrs(r["minutes"])}</div>')
        parts.append("</div>")
        cards.append("".join(parts))
    return '<div class="wk-scroll"><div class="wk-grid">' + "".join(cards) + "</div></div>"

def render_week(df: pd.DataFrame):
    if "week_offset" not in st.session_state:
        st.session_state["week_offset"] = 0
    c1, c2, c3, _ = st.columns([1, 1, 1, 5])
    if c1.button("Previous", icon=":material/chevron_left:", key="wk_prev"):
        st.session_state["week_offset"] -= 1
    if c2.button("This week", key="wk_now"):
        st.session_state["week_offset"] = 0
    if c3.button("Next", icon=":material/chevron_right:", key="wk_next"):
        st.session_state["week_offset"] += 1
    days = schedule.week_of(date.today(), st.session_state["week_offset"])
    with db() as con:
        rows = schedule.week_schedule(con, days)
    total = sum(r["minutes"] for r in rows)
    done = sum(r["coding_done"] for r in rows) + sum(r["design_done"] for r in rows)
    planned = sum(1 for r in rows if r["coding"] and not r["coding"].get("event")) + \
              sum(1 for r in rows if r["design"] and r["design"].get("minutes"))
    label = "This week" if st.session_state["week_offset"] == 0 else "Week of"
    span = f"{days[0].strftime('%b')} {days[0].day} – {days[-1].strftime('%b')} {days[-1].day}"
    st.markdown(
        f'<div class="wk-head"><div><div class="wk-sub">{label.upper()} · ⛷ 🏔 ❄</div><h3>{span}</h3></div>'
        f'<div class="wk-total">{done}/{planned} blocks done · ≈ {_hrs(total)} planned</div></div>',
        unsafe_allow_html=True)
    st.markdown(week_calendar_html(rows), unsafe_allow_html=True)

    # Day details: pick a day to see its problems and design step.
    st.subheader(":material/event_note: Day details")
    names = [f"{d.strftime('%a')} {d.day}" for d in days]
    default = next((i for i, r in enumerate(rows) if r["is_today"]), 0)
    try:
        pick = st.segmented_control("Day", names, default=names[default], key="wk_day",
                                    label_visibility="collapsed") or names[default]
    except (AttributeError, TypeError):  # segmented_control is newer Streamlit
        pick = st.radio("Day", names, index=default, horizontal=True, key="wk_day_r")
    r = rows[names.index(pick)]
    for title, at in r["interviews"]:
        st.info(f"**{title}** at {at}", icon=":material/star:")
    c = r["coding"]
    if c and not c.get("event"):
        st.markdown(f"**⛷ Coding: {c['focus']}** · {_hrs(c['minutes'])}")
        if c.get("note"):
            st.caption(c["note"])
        if c.get("categories") and c.get("problems"):
            picks = prep.new_focus_problems(load_catalog(), df, c["categories"], limit=c["problems"])
            for _, row in picks.iterrows():
                render_card(row, f"wk{r['date'].isoformat()}", reason=f"{c['focus']} day")
    elif c and c.get("note"):
        st.caption(c["note"])
    if r["design"] and r["design"].get("minutes"):
        with db() as con:
            plan = design.active_plan(con)
            status = design.plan_status(con, plan)
            render_plan_step(con, plan, r["design_idx"], status, f"wk{r['date'].isoformat()}", heading="🏔 ")
    if not (c or r["design"] or r["interviews"]):
        st.caption("Nothing planned for this day.")

# ── App ───────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(page_title="NeetCode Review", page_icon=":material/downhill_skiing:", layout="wide")
    st.markdown(skitheme.CSS, unsafe_allow_html=True)
    init_db()

    df   = load_problems()
    done = reviewed_today()
    weak_df  = weak_categories(df)
    weak_top = set(weak_df["category"].head(3))  # only tag the worst few, not every weak-ish category

    def weak_reason(category: str) -> str:
        return "One of your weaker patterns by struggle rate" if category in weak_top else ""

    st.markdown(
        skitheme.banner_html("Powder Day Problem Tracker", "Carve your way through NeetCode, one run at a time."),
        unsafe_allow_html=True,
    )
    if coach_error := st.session_state.pop("coach_error", None):
        st.warning(f"Coach unavailable: {coach_error}")
    st.caption(f"{len(df)} problems tracked · {len(done)} reviewed today")

    (tab_tonight, tab_week, tab_log, tab_design, tab_interviews,
     tab_queue, tab_recommend, tab_overdue, tab_browse, tab_stats) = st.tabs([
        ":material/nightlight: Tonight", ":material/calendar_month: This Week",
        ":material/edit_note: Practice Log", ":material/architecture: System Design",
        ":material/event: Interviews",
        ":material/downhill_skiing: Today's Runs", ":material/flag: Recommended", ":material/warning: Off-Piste",
        ":material/landscape: Browse by Pattern", ":material/bar_chart: Statistics",
    ])

    with tab_tonight:
        render_tonight(df, done)
    with tab_week:
        render_week(df)
    with tab_log:
        render_practice_log(df)
    with tab_design:
        render_system_design()
    with tab_interviews:
        render_interviews(df)

    # ── Today's Queue ────────────────────────────────────────────────────────
    with tab_queue:
        c1, c2 = st.columns(2)
        capacity = c1.select_slider("Daily review capacity", options=CAPACITY_OPTIONS, value=5)
        max_per_cat_pct = c2.select_slider(
            "Max per category (% of capacity)",
            options=MAX_PER_CATEGORY_PCT_OPTIONS, value=DEFAULT_MAX_PER_CATEGORY_PCT,
        )
        queue = build_queue(df, capacity, done, max_per_cat_frac=max_per_cat_pct / 100)

        if queue.empty:
            st.success("You've hit the lodge — today's runs are done!", icon=":material/local_cafe:")
        else:
            st.write(f"**{len(queue)} problems queued** (capacity: {capacity})")
            for _, row in queue.iterrows():
                render_card(row, "q", reason=weak_reason(row["category"]))

    # ── Recommended ──────────────────────────────────────────────────────────
    with tab_recommend:
        render_next_up("r")
        st.subheader("New problems to try")
        catalog_df = load_catalog()
        if catalog_df.empty:
            st.info(
                "No catalog data yet — run tracker.py to scrape NeetCode's full practice "
                "catalog (not just problems you've solved), then reload."
            )
        else:
            problem_set = st.radio("Problem set", PROBLEM_SETS, horizontal=True)
            if problem_set == "All":
                new_recs = recommend_new_problems(catalog_df, df, weak_df)
                if new_recs.empty:
                    st.success("No gaps found — every catalogued problem is already tracked!")
                else:
                    st.write(f"**{len(new_recs)} suggestions**, prioritizing untouched and weak patterns")
                    for _, row in new_recs.iterrows():
                        render_card(row, "rec", reason=row.get("reason", ""))
            else:
                set_df = problem_set_catalog(catalog_df, problem_set)
                todo, done_n = next_in_set(set_df, df, app_solved_urls())
                todo, hidden_n = hide_reviewed_today(todo, done)

                rank_key = f"ai_rank_{problem_set}"
                if st.button("Rank with AI", icon=":material/auto_awesome:", help="Order the next problems by your weak spots and prerequisites"):
                    with st.spinner("Claude is ranking your next problems…"):
                        ranking, err = ai_rank(todo, set_df, weak_df)
                    if err:
                        st.warning(f"AI ranking unavailable: {err}")
                    else:
                        st.session_state[rank_key] = ranking
                if st.session_state.get(rank_key):
                    todo = apply_ranking(todo, st.session_state[rank_key])
                st.progress(done_n / len(set_df) if len(set_df) else 0.0)
                st.caption(f"{done_n} of {len(set_df)} {problem_set} problems solved")
                if hidden_n:
                    st.caption(f"{hidden_n} attempted today — back tomorrow")
                if todo.empty:
                    if hidden_n:
                        st.success("Nothing left for today — attempted problems return tomorrow.")
                    else:
                        st.success(f"You've solved every {problem_set} problem!", icon=":material/emoji_events:")
                else:
                    # Same widget-count concern as the overdue tab: each card is a
                    # full form, so only render the next few, in list order.
                    show_n = st.select_slider("Show next N", options=SET_DISPLAY_OPTIONS, value=5)
                    st.write(f"**Next up in {problem_set}** — {len(todo)} to go")
                    for _, row in todo.head(show_n).iterrows():
                        render_card(row, f"set_{problem_set}", reason=row.get("reason", ""))

        st.subheader("Your weakest patterns")
        if weak_df.empty:
            st.info(f"Not enough review history yet (need ≥{MIN_ATTEMPTS_FOR_WEAKNESS} attempts in a pattern).")
        else:
            display = weak_df.copy()
            display["struggle rate"] = (display["weakness"] * 100).round(0).astype(int).astype(str) + "%"
            show_dataframe(
                display[["category", "attempts", "struggle rate"]],
                use_container_width=True, hide_index=True,
            )

    # ── Overdue ──────────────────────────────────────────────────────────────
    with tab_overdue:
        candidates = df[~df["url"].isin(done)].copy()
        if not candidates.empty:
            candidates["score"] = candidates.apply(score_row, axis=1)
            overdue = candidates[candidates["score"] >= 20].sort_values("score", ascending=False)
        else:
            overdue = pd.DataFrame()

        if overdue.empty:
            st.info("No overdue problems — you're on top of things!")
        else:
            # Rendering every overdue row unbounded (one full form + 4
            # buttons each) can mean hundreds of widgets on a well-used
            # tracker -- easily enough to freeze the browser tab. Cap what's
            # actually rendered and let the worst-scoring ones surface first.
            show_n = st.select_slider(
                "Show top N overdue", options=OVERDUE_DISPLAY_OPTIONS, value=20
            )
            st.write(f"**{len(overdue)} overdue problems** — showing the {min(show_n, len(overdue))} most urgent")
            for _, row in overdue.head(show_n).iterrows():
                render_card(row, "od", reason=weak_reason(row["category"]))

    # ── Browse by Pattern ────────────────────────────────────────────────────
    with tab_browse:
        search = st.text_input("Search", icon=":material/search:", placeholder="problem name or category…")
        diffs_present = [d for d in ["Easy", "Medium", "Hard"] if d in df["difficulty"].unique()]
        difficulty_filter = st.multiselect(
            "Trail rating", diffs_present, default=diffs_present, format_func=skitheme.DIFFICULTY_GLYPH.get
        )

        filtered = (
            df[
                df["name"].str.contains(search, case=False, na=False)
                | df["category"].str.contains(search, case=False, na=False)
            ]
            if search else df
        )
        if difficulty_filter:
            filtered = filtered[
                filtered["difficulty"].isin(difficulty_filter) | filtered["difficulty"].isna()
            ]

        for cat in sorted(filtered["category"].unique()):
            cat_df = filtered[filtered["category"] == cat]
            with st.expander(f"{cat}  ({len(cat_df)})"):
                for _, row in cat_df.iterrows():
                    last_res = row.get("last_result") or ""
                    last_rev = str(row.get("last_reviewed") or row.get("last_accepted") or "—")[:10]
                    star     = skitheme.star_html(16) + " " if row["starred"] else ""
                    source_tag = "<code>LC</code> " if row.get("source") == "leetcode" else ""
                    diff_html  = difficulty_badge_html(row.get("difficulty"))
                    st.markdown(
                        f"{star}{source_tag}[{row['name']}]({row['url']})  "
                        f"&nbsp; {diff_html} &nbsp; `{last_res or 'not reviewed'}` &nbsp; `{last_rev}`",
                        unsafe_allow_html=True,
                    )

    # ── Statistics ───────────────────────────────────────────────────────────
    with tab_stats:
        today_str = date.today().isoformat()
        week_ago  = (date.today() - timedelta(days=7)).isoformat()

        with db() as con:
            today_n = con.execute(
                "SELECT COUNT(*) FROM review_history WHERE date(reviewed_at, 'localtime')=?", (today_str,)
            ).fetchone()[0]
            week_n  = con.execute(
                "SELECT COUNT(*) FROM review_history WHERE date(reviewed_at, 'localtime')>=?", (week_ago,)
            ).fetchone()[0]
            total_n = con.execute("SELECT COUNT(*) FROM review_history").fetchone()[0]

        # Distinct problems ever solved, combining accepted_dates (LeetCode/
        # NeetCode's own history, independent of this app) with in-app
        # Solved clicks -- see load_problems()'s solved_count. Deliberately
        # separate from today_n/week_n/total_n above, which count in-app
        # review *activity*, not lifetime solves; conflating the two would
        # make "reviewed" claim credit for solves that happened long before
        # this app existed.
        lifetime_solves = int((df["solved_count"] > 0).sum())

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Reviewed today",  today_n)
        c2.metric("This week",       week_n)
        c3.metric("Reviews all-time", total_n)
        c4.metric("Lifetime solves", lifetime_solves)

        st.subheader("Avg days since last review — by pattern")
        df2          = df.copy()
        df2["ref"]   = df2.apply(
            lambda r: parse_date(r["last_reviewed"]) or parse_date(r["last_accepted"]), axis=1
        )
        df2["days"]  = df2["ref"].apply(
            lambda d: (date.today() - d).days if d else None
        )
        pattern_avg  = (
            df2.groupby("category")["days"]
            .mean()
            .dropna()
            .sort_values(ascending=False)
            .round(1)
            .rename("avg days since last review")
        )
        st.bar_chart(pattern_avg, color="#F0408F")

        st.subheader("Outcome breakdown")
        hist = recent_history(200)
        if not hist.empty:
            counts = hist["result"].value_counts().rename("count")
            st.bar_chart(counts, color="#14899B")

        st.subheader("Recent activity (last 30)")
        hist30 = recent_history(30)
        if hist30.empty:
            st.info("No review history yet — complete some problems to see activity here.")
        else:
            hist30["reviewed_at"] = hist30["reviewed_at"].str[:16]
            show_dataframe(hist30, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
