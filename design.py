"""System design practice: roadmaps, sessions scored on the interview
framework, suggestions, and design items on the Next up list. No Streamlit
here; dashboard.py owns the UI.

Content (patterns, questions, deep dives, cheat sheets, company pages,
roadmaps) is adapted from Grokking System Design by DesignGurus.io
(https://github.com/design-gurus/grokking-system-design), licensed CC BY 4.0.
See scripts/import_grokking.py for what was extracted and how.

Tables added (CREATE IF NOT EXISTS, safe on an existing problems.db):
  design_sessions  -- one row per practice question, mock or real round
  design_progress  -- roadmap items you've ticked off (questions tick themselves via sessions)
  design_settings  -- active roadmap
"""

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

import prep

HERE = Path(__file__).parent
CONTENT_PATH = HERE / "design_content.json"
PLANS_DIR = HERE / "design_plans"
GITHUB = "https://github.com/design-gurus/grokking-system-design/blob/main/"
FOLDERS = {"pattern": "patterns", "question": "questions", "deep_dive": "deep-dives",
           "cheat_sheet": "cheat-sheets", "company": "companies"}
CONTENT_KEYS = {"pattern": "patterns", "question": "questions", "deep_dive": "deep_dives",
                "cheat_sheet": "cheat_sheets", "company": "companies"}

SESSION_KINDS = ["practice", "mock", "interview"]
SESSION_MINUTES = 45          # the framework's full round
SCORE_LABELS = {1: "missed", 2: "partial", 3: "solid", 4: "strong"}
STEP_COLS = [f"s{i}" for i in range(1, 8)]   # one column per framework step
# Framework steps plus the cross-cutting things interviewers grade.
DESIGN_GAP_TAGS = [
    "requirements and scope", "estimation", "API", "data model", "high-level design", "deep dive",
    "bottlenecks and trade-offs", "failure handling", "right-sizing", "time management", "communication",
]
REVISIT_BELOW = 2.5           # average score under this makes a question worth redoing
RECENT_DAYS = 21
# Firms with no company page: use the pages of firms that hire for the same kind of role.
COMPANY_PEERS = {
    "voleon": ["d-e-shaw", "two-sigma", "hudson-river-trading", "jump-trading", "citadel", "jane-street"],
}


# ── Content ───────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def load_content() -> dict:
    return json.loads(CONTENT_PATH.read_text())


def item_url(kind: str, slug: str) -> str:
    return f"{GITHUB}{FOLDERS[kind]}/{slug}.md"


def item_title(kind: str, slug: str) -> str:
    entry = load_content()[CONTENT_KEYS[kind]].get(slug, {})
    return entry.get("title", slug.replace("-", " "))


def framework() -> list:
    return load_content()["framework"]


def _norm_title(s: str) -> str:
    """'Design a distributed cache (like Redis)' -> 'distributed cache'."""
    s = re.sub(r"\(.*?\)", " ", s.lower())
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(w for w in s.split() if w not in ("design", "a", "an", "the"))


def question_by_title(title: str) -> Optional[str]:
    """Slug for a question given its slug, its title, or a loose title like
    'distributed job scheduler' / 'Design a distributed cache (Redis)'."""
    if not title:
        return None
    qs = load_content()["questions"]
    t = title.strip().lower()
    if t in qs:
        return t
    want = _norm_title(title)
    if not want:
        return None
    for slug, q in qs.items():
        if q["title"].lower() == t or _norm_title(q["title"]) == want or slug == "design-" + want.replace(" ", "-"):
            return slug
    for slug, q in qs.items():  # "job scheduler" -> "Design a distributed job scheduler (like Cron)"
        if want in _norm_title(q["title"]):
            return slug
    return None


def pattern_slug(name: str) -> Optional[str]:
    ps = load_content()["patterns"]
    n = name.strip().lower()
    if n in ps:
        return n
    for slug, p in ps.items():
        if p["title"].lower() == n or slug.replace("-", " ") == n:
            return slug
    return None


def all_plans() -> list:
    """Custom plans (design_plans/*.json, dated) first, then the repo's roadmaps."""
    custom = [json.loads(p.read_text()) for p in sorted(PLANS_DIR.glob("*.json"))]
    for p in custom:
        p["custom"] = True
    return custom + [dict(r, custom=False) for r in load_content()["roadmaps"]]


def get_plan(slug: str) -> Optional[dict]:
    return next((p for p in all_plans() if p["slug"] == slug), None)


def company_pages(company: str) -> list:
    """Company page slugs for an interview's company (its own page, or peers)."""
    if not company:
        return []
    key = company.strip().lower()
    comps = load_content()["companies"]
    slug = key.replace(" ", "-").replace(".", "-")
    if slug in comps:
        return [slug]
    for k, peers in COMPANY_PEERS.items():
        if k in key:
            return [p for p in peers if p in comps]
    return []


# ── Schema ────────────────────────────────────────────────────────────────────

def init_design_tables(con: sqlite3.Connection) -> None:
    prep.init_prep_tables(con)  # next_up (with track) lives there
    con.executescript(f"""
        CREATE TABLE IF NOT EXISTS design_sessions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            session_at      TEXT NOT NULL,            -- local ISO timestamp
            question_slug   TEXT,                     -- NULL for prompts not in the catalog
            title           TEXT NOT NULL,
            kind            TEXT NOT NULL DEFAULT 'practice',   -- practice / mock / interview
            minutes         INTEGER,
            {", ".join(f"{c} INTEGER" for c in STEP_COLS)},     -- 1-4 per framework step, NULL = not reached
            patterns_used   TEXT NOT NULL DEFAULT '', -- comma-separated pattern slugs
            patterns_missed TEXT NOT NULL DEFAULT '', -- patterns the walkthrough used that you didn't
            missed          TEXT NOT NULL DEFAULT '', -- what you missed, in your words
            notes           TEXT NOT NULL DEFAULT '',
            diagram_url     TEXT NOT NULL DEFAULT '',
            gap_tags        TEXT NOT NULL DEFAULT '',
            takeaway        TEXT NOT NULL DEFAULT '',
            coach_feedback  TEXT NOT NULL DEFAULT '',
            coached_at      TEXT,
            interview_id    INTEGER REFERENCES interviews(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS design_progress (
            plan_slug TEXT NOT NULL,
            item_key  TEXT NOT NULL,                  -- "pattern:caching" or "step:3" for a whole step
            done_at   TEXT NOT NULL,
            PRIMARY KEY (plan_slug, item_key)
        );
        CREATE TABLE IF NOT EXISTS design_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)


def get_setting(con, key: str, default: str = "") -> str:
    row = con.execute("SELECT value FROM design_settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(con, key: str, value: str) -> None:
    con.execute("INSERT INTO design_settings (key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    con.commit()


def active_plan(con) -> dict:
    slug = get_setting(con, "active_plan", "voleon-3-week")
    return get_plan(slug) or all_plans()[0]


# ── Sessions ──────────────────────────────────────────────────────────────────

def _slugs(names: Iterable[str]) -> list:
    out = []
    for n in names or []:
        s = pattern_slug(n) or n
        if s not in out:
            out.append(s)
    return out


def log_session(con, title: str = "", question: str = "", kind: str = "practice",
                minutes: Optional[int] = None, scores: Optional[dict] = None,
                patterns_used: Iterable[str] = (), patterns_missed: Iterable[str] = (),
                missed: str = "", notes: str = "", diagram_url: str = "",
                gap_tags: Iterable[str] = (), takeaway: str = "",
                interview_id: Optional[int] = None, session_at: Optional[str] = None) -> int:
    """scores: {step number or step name: 1-4}; steps you didn't reach stay NULL."""
    if kind not in SESSION_KINDS:
        raise ValueError(f"kind must be one of {SESSION_KINDS}")
    slug = question_by_title(question or title)
    if not (title or slug):
        raise ValueError("a session needs a question or a title")
    title = title or load_content()["questions"][slug]["title"]
    bad = [t for t in gap_tags if t not in DESIGN_GAP_TAGS]
    if bad:
        raise ValueError(f"unknown gap_tags {bad}; allowed: {DESIGN_GAP_TAGS}")
    names = {f["name"].lower(): f["step"] for f in framework()}
    step_scores = {}
    for k, v in (scores or {}).items():
        step = int(k) if str(k).isdigit() else names.get(str(k).lower())
        if step is None or not 1 <= step <= 7:
            raise ValueError(f"unknown framework step {k!r}")
        if v is not None:
            if int(v) not in SCORE_LABELS:
                raise ValueError(f"score for {k!r} must be 1-4")
            step_scores[f"s{step}"] = int(v)
    cols = ["session_at", "question_slug", "title", "kind", "minutes", *step_scores, "patterns_used",
            "patterns_missed", "missed", "notes", "diagram_url", "gap_tags", "takeaway", "interview_id"]
    vals = [session_at or prep._now_local(), slug, title.strip(), kind, minutes, *step_scores.values(),
            ",".join(_slugs(patterns_used)), ",".join(_slugs(patterns_missed)), missed, notes, diagram_url,
            prep.join_tags(gap_tags), takeaway, interview_id]
    cur = con.execute(f"INSERT INTO design_sessions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
    con.commit()
    return cur.lastrowid


def save_design_coaching(con, session_id: int, feedback: str, gap_tags: Iterable[str],
                         takeaway: str, next_drill=None) -> None:
    row = con.execute("SELECT gap_tags FROM design_sessions WHERE id=?", (session_id,)).fetchone()
    if row is None:
        raise KeyError(session_id)
    merged = prep.join_tags(prep.split_tags(row[0]) + [t for t in gap_tags if t in DESIGN_GAP_TAGS])
    con.execute("UPDATE design_sessions SET coach_feedback=?, gap_tags=?, takeaway=?, coached_at=? WHERE id=?",
                (feedback, merged, takeaway, prep._now_local(), session_id))
    con.commit()
    if next_drill:
        add_design_next_up(con, next_drill, session_id)


def load_sessions(con, days: Optional[int] = None) -> pd.DataFrame:
    q = "SELECT * FROM design_sessions"
    params = ()
    if days is not None:
        q += " WHERE session_at >= ?"
        params = ((datetime.now() - timedelta(days=days)).isoformat(),)
    return pd.read_sql_query(q + " ORDER BY session_at DESC, id DESC", con, params=params)


def session_average(row) -> Optional[float]:
    vals = [row[c] for c in STEP_COLS if pd.notna(row.get(c))]
    return sum(vals) / len(vals) if vals else None


def step_averages(sessions: pd.DataFrame) -> pd.Series:
    """Average score per framework step (named), NaN where never scored."""
    names = [f["name"] for f in framework()]
    if sessions.empty:
        return pd.Series([float("nan")] * 7, index=names)
    return pd.Series([sessions[c].mean() for c in STEP_COLS], index=names)


def weakest_steps(sessions: pd.DataFrame, n: int = 2) -> list:
    avgs = step_averages(sessions).dropna().sort_values()
    return [(name, round(v, 1)) for name, v in avgs.head(n).items() if v < 3.5]


def missed_patterns(sessions: pd.DataFrame) -> dict:
    """{pattern slug: times missed} across sessions."""
    counts = {}
    for val in sessions.get("patterns_missed", pd.Series(dtype=str)).fillna(""):
        for s in prep.split_tags(val):
            counts[s] = counts.get(s, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


# ── Roadmap progress ──────────────────────────────────────────────────────────

def item_key(item: dict) -> str:
    return f"{item['kind']}:{item['slug']}"


def done_items(con, plan_slug: str) -> set:
    """Ticked items plus every question you've logged a session for."""
    ticked = {r[0] for r in con.execute("SELECT item_key FROM design_progress WHERE plan_slug=?", (plan_slug,))}
    practiced = {f"question:{r[0]}" for r in con.execute(
        "SELECT DISTINCT question_slug FROM design_sessions WHERE question_slug IS NOT NULL")}
    return ticked | practiced


def set_item_done(con, plan_slug: str, key: str, done: bool) -> None:
    if done:
        con.execute("INSERT OR IGNORE INTO design_progress (plan_slug, item_key, done_at) VALUES (?,?,?)",
                    (plan_slug, key, prep._now_local()))
    else:
        con.execute("DELETE FROM design_progress WHERE plan_slug=? AND item_key=?", (plan_slug, key))
    con.commit()


def step_done(step: dict, idx: int, done: set) -> bool:
    if f"step:{idx}" in done:
        return True
    return bool(step["items"]) and all(item_key(i) in done for i in step["items"])


def plan_status(con, plan: dict, today: Optional[date] = None) -> dict:
    """Where you are in a plan: today's step (dated plans) or the first open
    step, earlier steps still open, and counts."""
    today = today or date.today()
    done = done_items(con, plan["slug"])
    steps = plan["steps"]
    flags = [step_done(s, i, done) for i, s in enumerate(steps)]
    current = behind = None
    if any("date" in s for s in steps):
        dated = [(i, date.fromisoformat(s["date"])) for i, s in enumerate(steps) if "date" in s]
        today_idx = next((i for i, d in dated if d == today), None)
        current = today_idx if today_idx is not None else next((i for i, d in dated if d > today), None)
        behind = [i for i, d in dated if d < today and not flags[i] and steps[i].get("minutes", 1) > 0]
    else:
        current = next((i for i, f in enumerate(flags) if not f), None)
        behind = []
    return {"done": done, "flags": flags, "current": current, "behind": behind or [],
            "completed": sum(flags), "total": len(steps)}


# ── Suggestions ───────────────────────────────────────────────────────────────

def suggest_questions(con, sessions: pd.DataFrame, plan: dict, company: str = "",
                      today: Optional[date] = None, limit: int = 3, exclude: Iterable[str] = ()) -> list:
    """[(slug, reason)] ranked: upcoming in your plan, uses patterns you've
    missed, asked by the interview's firm (or its peers), revisit after a weak
    score, and never done. Questions done in the last 5 days are held back."""
    today = today or date.today()
    content = load_content()
    qs = content["questions"]
    status = plan_status(con, plan, today)
    upcoming = {}
    for i, s in enumerate(plan["steps"]):
        if status["flags"][i]:
            continue
        if "date" in s and not (today < date.fromisoformat(s["date"]) <= today + timedelta(days=7)):
            continue
        for it in s["items"]:
            if it["kind"] == "question":
                when = date.fromisoformat(s["date"]) if "date" in s else None
                upcoming.setdefault(it["slug"], f"{when.strftime('%b')} {when.day}" if when else s["title"])
    weak_pats = missed_patterns(sessions.head(20))
    firm_qs = {}
    for page in company_pages(company):
        for q in content["companies"][page]["questions"]:
            firm_qs.setdefault(q, content["companies"][page]["title"])
    last_done, last_avg = {}, {}
    for _, r in sessions.iterrows():
        slug = r["question_slug"]
        if isinstance(slug, str) and slug not in last_done:
            last_done[slug] = datetime.fromisoformat(r["session_at"][:19]).date()
            last_avg[slug] = session_average(r)

    scored, exclude = [], set(exclude)  # e.g. questions already on the Next up list
    for slug, q in qs.items():
        if slug in exclude:
            continue
        s, why = 0.0, []
        if slug in upcoming:
            s += 5; why.append(f"in your plan ({upcoming[slug]})")
        overlap = [p for p in q["patterns"] if p in weak_pats]
        if overlap:
            s += 2 * len(overlap)
            why.append("uses " + ", ".join(item_title("pattern", p).lower() for p in overlap[:2]) + ", which you've missed")
        if slug in firm_qs:
            s += 3; why.append(f"{firm_qs[slug]} asks it")
        if slug in last_done:
            if (today - last_done[slug]).days < 5:
                continue
            if last_avg[slug] is not None and last_avg[slug] < REVISIT_BELOW:
                s += 3; why.append(f"revisit: you averaged {last_avg[slug]:.1f}/4")
        else:
            s += 1
        if q.get("section") == "AI and LLM systems" and slug not in firm_qs:
            s -= 1  # less likely for this role unless the firm asks
        if why:
            text = "; ".join(why)
            scored.append((s, slug, text[0].upper() + text[1:]))
    scored.sort(key=lambda t: -t[0])
    return [(slug, why) for _, slug, why in scored[:limit]]


# ── Next up (design track) ────────────────────────────────────────────────────

def _resolve_design(d: dict):
    """next_up resolver: a design 'problem' must be a catalog question; its
    link is the walkthrough (to open after trying it)."""
    slug = question_by_title(d.get("problem_name") or d.get("title"))
    if slug:
        return item_url("question", slug), "System design", load_content()["questions"][slug].get("difficulty")
    return None


def add_design_next_up(con, next_drill, session_id: Optional[int] = None) -> Optional[int]:
    d = prep.normalize_drill(next_drill)
    if d and d["kind"] == "problem" and not d["minutes"]:
        d["minutes"] = SESSION_MINUTES
    return prep.add_next_up(con, d, track="design", resolve=_resolve_design, design_session_id=session_id)
