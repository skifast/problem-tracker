"""Log practice attempts (and optional coaching) from JSON -- used by the
"log-practice" Claude skill after a practice session in chat, and handy by hand.

    venv/bin/python log_attempt.py attempts.json          # or pipe JSON on stdin
    venv/bin/python log_attempt.py --dry-run attempts.json

Input: one object or a list of objects:
  problem_name   (required)  e.g. "Find the Winner of the Circular Game" or "Order matching"
  outcome        (required)  Solved / Hint / Failed
  problem_url, category, minutes, hints, approach, bugs, code, notes,
  gap_tags (list), takeaway, attempted_at (local ISO), source
  interview      optional text matched against upcoming interview titles/companies
  coach          optional {"feedback", "gap_tags", "takeaway", "next_drill"}
                 next_drill: {"kind": "problem"|"drill", "title", "problem_name",
                              "description", "minutes"} -- added to the Next up list

System design sessions: add "type": "design" and use
  title or question (catalog title/slug), kind (practice/mock/interview), minutes,
  scores {step number or name: 1-4}, patterns_used, patterns_missed (names or slugs),
  missed, notes, diagram_url, gap_tags (design list), takeaway, interview, session_at,
  coach {feedback, gap_tags, takeaway, next_drill} -- next_drill goes on the design list.

If problem_url is missing, the name is looked up (case-insensitive) in your
tracked problems and the NeetCode catalog to fill in url/category/source, so
the attempt also counts as a review. Problems that aren't on NeetCode/LeetCode
(custom prompts) are logged without a link.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import design
import prep

DB_PATH = Path(__file__).parent / "problems.db"


def match_interview(con, text: str):
    """Soonest upcoming interview whose title or company contains `text`."""
    if not text:
        return None
    up = prep.upcoming_interviews(con)
    t = text.lower()
    for _, r in up.iterrows():
        if t in str(r["title"]).lower() or (r["company"] and t in str(r["company"]).lower()):
            return int(r["id"]), r["title"]
    return None


def resolve_design(con, item: dict) -> dict:
    a = dict(item)
    if not (a.get("title") or a.get("question")):
        raise ValueError(f"a design session needs a title or question: {item!r}")
    a["_question_slug"] = design.question_by_title(a.get("question") or a.get("title"))
    m = match_interview(con, a.pop("interview", "") or "")
    a["interview_id"], a["_interview_title"] = (m[0], m[1]) if m else (a.get("interview_id"), None)
    bad = [t for t in a.get("gap_tags", []) if t not in design.DESIGN_GAP_TAGS]
    if bad:
        raise ValueError(f"unknown design gap_tags {bad}; allowed: {design.DESIGN_GAP_TAGS}")
    return a


def write_design(con, a: dict) -> int:
    sid = design.log_session(
        con, title=a.get("title", ""), question=a.get("question", ""), kind=a.get("kind", "practice"),
        minutes=a.get("minutes"), scores=a.get("scores"), patterns_used=a.get("patterns_used", []),
        patterns_missed=a.get("patterns_missed", []), missed=a.get("missed", ""), notes=a.get("notes", ""),
        diagram_url=a.get("diagram_url", ""), gap_tags=a.get("gap_tags", []), takeaway=a.get("takeaway", ""),
        interview_id=a.get("interview_id"), session_at=a.get("session_at"))
    c = a.get("coach")
    if c:
        nd = prep.normalize_drill(c.get("next_drill"))
        feedback = c.get("feedback", "")
        if nd:
            est = f" (about {nd['minutes']} min)" if nd.get("minutes") else ""
            feedback += f"\n\nNext up: {nd['title']}{est}. Added to your design Next up list."
        design.save_design_coaching(con, sid, feedback, c.get("gap_tags", []),
                                    c.get("takeaway") or a.get("takeaway", ""), nd)
    return sid


def resolve(con, item: dict) -> dict:
    """Fill url/category/source/interview_id; returns what will be written."""
    if item.get("type") == "design":
        return resolve_design(con, item)
    a = dict(item)
    if not a.get("problem_name") or a.get("outcome") not in prep.OUTCOMES:
        raise ValueError(f"each attempt needs problem_name and outcome in {prep.OUTCOMES}: {item!r}")
    if not a.get("problem_url"):
        hit = prep.lookup_problem(con, a["problem_name"])
        if hit:
            a["problem_url"], cat, a["source"] = hit[0], hit[1], hit[2] or "neetcode"
            a.setdefault("category", cat)
            a["category"] = a["category"] or cat
    if "interview_id" not in a:
        m = match_interview(con, a.pop("interview", "") or "")
        a["interview_id"] = m[0] if m else None
        a["_interview_title"] = m[1] if m else None
    unknown = [t for t in a.get("gap_tags", []) if t not in prep.GAP_TAGS]
    if unknown:
        raise ValueError(f"unknown gap_tags {unknown}; allowed: {prep.GAP_TAGS}")
    return a


def write(con, a: dict) -> int:
    fields = {k: a.get(k) for k in ("problem_url", "category", "minutes", "approach", "bugs",
                                    "code", "notes", "takeaway", "interview_id", "attempted_at")}
    attempt_id = prep.log_attempt(
        con, a["problem_name"], a["outcome"],
        hints=int(a.get("hints") or 0), gap_tags=a.get("gap_tags", []),
        source=a.get("source") or ("leetcode" if "leetcode.com" in (a.get("problem_url") or "") else "neetcode"),
        **{k: (v if v is not None else ("" if k in ("approach", "bugs", "code", "notes", "takeaway", "category") else None))
           for k, v in fields.items()},
    )
    c = a.get("coach")
    if c:
        nd = prep.normalize_drill(c.get("next_drill"))
        feedback = c.get("feedback", "")
        if nd:
            est = f" (about {nd['minutes']} min)" if nd.get("minutes") else ""
            feedback += f"\n\nNext up: {nd['title']}{est}. Added to your Next up list."
        prep.save_coaching(con, attempt_id, feedback, c.get("gap_tags", []),
                           c.get("takeaway") or a.get("takeaway", ""), next_drill=nd)
    return attempt_id


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("json_file", nargs="?", help="JSON file (default: stdin)")
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--dry-run", action="store_true", help="show what would be written, write nothing")
    args = ap.parse_args(argv)

    raw = Path(args.json_file).read_text() if args.json_file else sys.stdin.read()
    data = json.loads(raw)
    items = data if isinstance(data, list) else [data]

    if not Path(args.db).exists():
        print(f"{args.db} not found", file=sys.stderr)
        return 1
    con = sqlite3.connect(args.db)
    con.execute("PRAGMA foreign_keys = ON")
    design.init_design_tables(con)  # safe on a DB the dashboard hasn't opened yet (includes prep tables)

    resolved = [resolve(con, it) for it in items]  # validate everything before writing anything
    results = []
    for a in resolved:
        if a.get("type") == "design":
            row = {"design_session": a.get("title") or a.get("question"),
                   "catalog_question": a["_question_slug"] or "(not in catalog)",
                   "interview": a.get("_interview_title")}
            if not args.dry_run:
                row["session_id"] = write_design(con, a)
        else:
            row = {"problem": a["problem_name"], "outcome": a["outcome"],
                   "linked_to": a.get("problem_url") or "(no link; custom problem)",
                   "interview": a.get("_interview_title")}
            if not args.dry_run:
                row["attempt_id"] = write(con, a)
        results.append(row)
    print(json.dumps({"dry_run": args.dry_run, "attempts": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
