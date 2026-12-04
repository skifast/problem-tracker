"""Coding Problem Spaced Repetition Dashboard — run: streamlit run dashboard.py"""

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import os

import pandas as pd
import streamlit as st

import calendar_ics
import coach
import prep

DESKTOP   = Path(__file__).parent
DB_PATH   = DESKTOP / "problems.db"
CAPACITY_OPTIONS = [3, 5, 8, 12, 20]
OVERDUE_DISPLAY_OPTIONS = [10, 20, 30, 50, 100]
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
        """)
        prep.init_prep_tables(con)  # attempts + interviews (prep.py)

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
    columns = ["url", "name", "category", "difficulty", "source"]
    with db() as con:
        try:
            return pd.read_sql_query(f"SELECT {', '.join(columns)} FROM catalog", con)
        except (sqlite3.OperationalError, pd.errors.DatabaseError):
            return pd.DataFrame(columns=columns)

def reviewed_today() -> set:
    today = date.today().isoformat()
    with db() as con:
        rows = con.execute(
            "SELECT DISTINCT problem_url FROM review_history WHERE date(reviewed_at)=?",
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

def record_review(url: str, result: str, notes: str = ""):
    with db() as con:
        con.execute(
            "INSERT INTO review_history (problem_url, reviewed_at, result, notes) VALUES (?,?,?,?)",
            (url, datetime.utcnow().isoformat(), result, notes),
        )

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

def score_row(row) -> float:
    ref = parse_date(row.get("last_reviewed")) or parse_date(row.get("last_accepted"))
    age = (date.today() - ref).days if ref else 999

    s = float(age) * 2.0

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
    # score_fn lets the Tonight tab boost the next interview's topics
    # (prep.make_plan_scorer) without changing the plain review queue.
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

# ── UI helpers ────────────────────────────────────────────────────────────────

# Older Streamlit (e.g. conda base on Python 3.9) lacks some newer arguments
# and widgets. These wrappers try the new form first and fall back, same idea
# as show_dataframe() above.

PICK_PROMPT = "— Search tracked + NeetCode catalog problems —"

def pick_selectbox(container, label, options):
    """Selectbox that starts empty. Returns None until something is picked."""
    try:
        return container.selectbox(label, options, index=None, placeholder=PICK_PROMPT)
    except TypeError:  # no index=None / placeholder before Streamlit 1.27
        choice = container.selectbox(label, [PICK_PROMPT] + list(options))
        return None if choice == PICK_PROMPT else choice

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

BADGE = {
    "Solved": ("✅", "#2e7d32"),
    "Hint":   ("💡", "#e65100"),
    "Failed": ("❌", "#c62828"),
    "Skip":   ("⏭",  "#757575"),
}

DIFFICULTY_COLOR = {
    "Easy":   "#2e7d32",
    "Medium": "#e65100",
    "Hard":   "#c62828",
}

def difficulty_badge_html(difficulty) -> str:
    if not difficulty or pd.isna(difficulty):
        return ""
    color = DIFFICULTY_COLOR.get(difficulty, "#555")
    return (
        f'<span style="background:{color};color:white;padding:1px 8px;'
        f'border-radius:10px;font-size:0.8em">{difficulty}</span>'
    )

def render_card(row, key_suffix: str, reason: str = ""):
    url       = row["url"]
    name      = row["name"]
    cat       = row["category"]
    starred   = row.get("starred", 0)
    source    = row.get("source", "neetcode")
    solved    = int(row.get("solved_count",   0))
    struggled = int(row.get("struggle_count", 0))
    last_res  = row.get("last_result") or ""
    last_rev  = str(row.get("last_reviewed") or row.get("last_accepted") or "—")[:10]

    star = "⭐ " if starred else ""
    emoji, color = BADGE.get(last_res, ("", "#555"))
    badge_html = (
        f'<span style="background:{color};color:white;padding:1px 8px;'
        f'border-radius:10px;font-size:0.8em">{emoji} {last_res}</span>'
    ) if last_res else ""
    source_html = (
        '<span style="background:#333;color:white;padding:1px 8px;'
        'border-radius:10px;font-size:0.8em">LeetCode-only</span>'
    ) if source == "leetcode" else ""
    diff_html = difficulty_badge_html(row.get("difficulty"))

    st.markdown(
        f"**{star}{name}** &nbsp; "
        f'<code style="font-size:0.8em">{cat}</code> &nbsp; {diff_html} &nbsp; {badge_html} &nbsp; {source_html}',
        unsafe_allow_html=True,
    )
    if reason:
        st.caption(f"💡 {reason}")
    st.caption(f"Last seen: {last_rev} · Solved {solved}× · Struggled {struggled}×")
    link_label = "Open on LeetCode ↗" if source == "leetcode" else "Open in NeetCode ↗"
    st.markdown(f"[{link_label}]({url})")

    with st.form(key=f"form_{key_suffix}_{url}"):
        notes = st.text_input("Notes", placeholder="What tripped you up? (optional)")
        c1, c2, c3, c4 = st.columns(4)
        solved_btn = c1.form_submit_button("✅ Solved")
        hint_btn   = c2.form_submit_button("💡 Hint")
        failed_btn = c3.form_submit_button("❌ Failed")
        skip_btn   = c4.form_submit_button("⏭ Skip")

    if solved_btn or hint_btn or failed_btn or skip_btn:
        # Cards can come from `catalog` (a recommended problem never before
        # tracked) as well as `problems` -- ensure_tracked is a no-op for
        # anything already tracked, so this is safe unconditionally.
        ensure_tracked(url, name, cat, source)
    if solved_btn:
        record_review(url, "Solved", notes)
        rerun()
    if hint_btn:
        record_review(url, "Hint", notes)
        rerun()
    if failed_btn:
        record_review(url, "Failed", notes)
        rerun()
    if skip_btn:
        record_review(url, "Skip", notes)
        rerun()

    st.markdown("---")


# ── Interview prep tabs (data logic lives in prep.py / coach.py) ─────────────

OTHER_PROBLEM = "— Not in the list (enter below) —"

def _interview_label(row) -> str:
    d = prep.days_until(row["scheduled_at"])
    when = "today" if d == 0 else ("tomorrow" if d == 1 else f"in {d} days")
    return f"{row['title']} — {str(row['scheduled_at'])[:16].replace('T', ' ')} ({when})"

def render_tonight(df: pd.DataFrame, done: set):
    with db() as con:
        upcoming = prep.upcoming_interviews(con)
        recent   = prep.load_attempts(con, days=prep.GAP_WINDOW_DAYS)
    interview, focus = prep.focus_topics(upcoming)

    # 1. What tonight is for
    if not upcoming.empty:
        nxt = upcoming.iloc[0]
        st.subheader(f"📅 Next: {_interview_label(nxt)}")
        if focus:
            st.caption("Tonight's queue is weighted toward: " + ", ".join(focus))
        else:
            st.caption("Add likely topics to this interview in the Interviews tab to steer tonight's queue.")
    else:
        st.info("No upcoming interviews. Add one in the Interviews tab and the plan will weight its topics.")

    # 2. Habits to practice, from the gaps you've been tagging
    gaps = prep.gap_counts(recent)
    st.subheader("🎯 Habits to practice tonight")
    if gaps.empty:
        st.caption("No gap tags in the last two weeks yet. Log attempts in Practice Log (or let the coach tag them).")
    for tag, cnt, drill in prep.top_drills(gaps):
        st.markdown(f"**{tag}** · tagged {cnt}× in the last 2 weeks  \n{drill}")

    # 3. Recent takeaways, so last night's lesson is the first thing you see
    takeaways = recent[recent["takeaway"].fillna("") != ""].head(3)
    if not takeaways.empty:
        st.subheader("📝 Recent takeaways")
        for _, a in takeaways.iterrows():
            st.markdown(f"- **{a['problem_name']}**: {a['takeaway']}")

    # 4. Fresh problems in the interview's topics
    if focus:
        st.subheader("🆕 New problems for the interview topics")
        fresh = prep.new_focus_problems(load_catalog(), df, focus)
        if fresh.empty:
            st.caption("No untried catalog problems in those topics (or catalog not scraped yet).")
        for _, row in fresh.iterrows():
            render_card(row, "tn", reason=f"Untried {row['category']} problem")

    # 5. Spaced-repetition reviews, boosted toward the focus topics
    st.subheader("🔁 Reviews")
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
    clean = "✅" if a["outcome"] == "Solved" and not a["hints"] else BADGE.get(a["outcome"], ("",))[0]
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
        if coach.api_available():
            if c1.button("🧭 Coach this attempt", key=f"coach_{a['id']}"):
                with st.spinner("Asking Claude…"):
                    try:
                        r = coach.coach_attempt(attempt, recent_gaps, next_iv)
                    except Exception as e:  # network/key problems shouldn't kill the page
                        st.error(f"Coach call failed: {e}")
                    else:
                        with db() as con:
                            prep.save_coaching(con, int(a["id"]), coach.format_feedback(r),
                                               r["gap_tags"], r["takeaway"] or a["takeaway"])
                        rerun()
        else:
            c1.caption("Set ANTHROPIC_API_KEY to coach in-app, or use the export →")
        show_export = toggle(c2, "Export for Claude chat", key=f"exp_{a['id']}")
        if show_export:
            st.caption("Copy this into Claude, then paste the JSON reply below.")
            show_code(coach.build_coach_prompt(attempt, recent_gaps, next_iv))
            reply = st.text_area("Paste Claude's reply", key=f"reply_{a['id']}", height=120)
            if st.button("Save reply", key=f"save_reply_{a['id']}") and reply.strip():
                try:
                    r = coach.parse_coach_reply(reply)
                except ValueError as e:
                    st.error(str(e))
                else:
                    with db() as con:
                        prep.save_coaching(con, int(a["id"]), coach.format_feedback(r),
                                           r["gap_tags"], r["takeaway"] or a["takeaway"])
                    rerun()

def render_practice_log(df: pd.DataFrame):
    with db() as con:
        upcoming = prep.upcoming_interviews(con)
        attempts = prep.load_attempts(con)
    recent = attempts[attempts["attempted_at"] >= (datetime.now() - timedelta(days=prep.GAP_WINDOW_DAYS)).isoformat()]
    recent_gaps = prep.gap_counts(recent).to_dict()
    _, focus = prep.focus_topics(upcoming)
    next_iv = upcoming.iloc[0].to_dict() if not upcoming.empty else None

    st.subheader("➕ Log an attempt")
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

    st.subheader("➕ Add an interview")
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

    st.subheader("📥 Import from Google Calendar")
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

# ── App ───────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(page_title="Interview Prep", page_icon="🧠", layout="wide")
    init_db()

    df   = load_problems()
    done = reviewed_today()
    weak_df  = weak_categories(df)
    weak_top = set(weak_df["category"].head(3))  # only tag the worst few, not every weak-ish category

    def weak_reason(category: str) -> str:
        return "One of your weaker patterns by struggle rate" if category in weak_top else ""

    st.title("🧠 Interview Prep")
    st.caption(f"{len(df)} problems tracked · {len(done)} reviewed today")

    (tab_tonight, tab_log, tab_interviews, tab_queue, tab_recommend,
     tab_overdue, tab_browse, tab_stats) = st.tabs([
        "🌙 Tonight", "📝 Practice Log", "📅 Interviews",
        "📋 Today's Queue", "🎯 Recommended", "🚨 Overdue", "📂 Browse by Pattern", "📊 Statistics",
    ])

    with tab_tonight:
        render_tonight(df, done)
    with tab_log:
        render_practice_log(df)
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
            st.success("🎉 You've completed today's review queue!")
        else:
            st.write(f"**{len(queue)} problems queued** (capacity: {capacity})")
            for _, row in queue.iterrows():
                render_card(row, "q", reason=weak_reason(row["category"]))

    # ── Recommended ──────────────────────────────────────────────────────────
    with tab_recommend:
        st.subheader("🆕 New problems to try")
        catalog_df = load_catalog()
        if catalog_df.empty:
            st.info(
                "No catalog data yet — run tracker.py to scrape NeetCode's full practice "
                "catalog (not just problems you've solved), then reload."
            )
        else:
            new_recs = recommend_new_problems(catalog_df, df, weak_df)
            if new_recs.empty:
                st.success("No gaps found — every catalogued problem is already tracked!")
            else:
                st.write(f"**{len(new_recs)} suggestions**, prioritizing untouched and weak patterns")
                for _, row in new_recs.iterrows():
                    render_card(row, "rec", reason=row.get("reason", ""))

        st.subheader("📉 Your weakest patterns")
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
        search = st.text_input("🔍 Search", placeholder="problem name or category…")
        diffs_present = [d for d in ["Easy", "Medium", "Hard"] if d in df["difficulty"].unique()]
        difficulty_filter = st.multiselect("Difficulty", diffs_present, default=diffs_present)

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
                    star     = "⭐ " if row["starred"] else ""
                    emoji    = BADGE.get(last_res, ("",))[0]
                    source_tag = "🔶 " if row.get("source") == "leetcode" else ""
                    diff_html  = difficulty_badge_html(row.get("difficulty"))
                    st.markdown(
                        f"{star}{source_tag}[{row['name']}]({row['url']})  "
                        f"&nbsp; {diff_html} &nbsp; {emoji} `{last_res or 'not reviewed'}` &nbsp; `{last_rev}`",
                        unsafe_allow_html=True,
                    )

    # ── Statistics ───────────────────────────────────────────────────────────
    with tab_stats:
        today_str = date.today().isoformat()
        week_ago  = (date.today() - timedelta(days=7)).isoformat()

        with db() as con:
            today_n = con.execute(
                "SELECT COUNT(*) FROM review_history WHERE date(reviewed_at)=?", (today_str,)
            ).fetchone()[0]
            week_n  = con.execute(
                "SELECT COUNT(*) FROM review_history WHERE date(reviewed_at)>=?", (week_ago,)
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
        st.bar_chart(pattern_avg)

        st.subheader("Outcome breakdown")
        hist = recent_history(200)
        if not hist.empty:
            counts = hist["result"].value_counts().rename("count")
            st.bar_chart(counts)

        st.subheader("Recent activity (last 30)")
        hist30 = recent_history(30)
        if hist30.empty:
            st.info("No review history yet — complete some problems to see activity here.")
        else:
            hist30["reviewed_at"] = hist30["reviewed_at"].str[:16]
            show_dataframe(hist30, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
