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

import prep

DB_PATH = Path(__file__).parent / "problems.db"


def lookup_problem(con, name: str):
    """(url, category, source) for an exact name match, tracked problems first."""
    for table in ("problems", "catalog"):
        try:
            row = con.execute(
                f"SELECT url, category, source FROM {table} WHERE lower(name)=lower(?) LIMIT 1",
                (name.strip(),),
            ).fetchone()
        except sqlite3.OperationalError:  # catalog may not exist on an old DB
            row = None
        if row:
            return row
    return None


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


def resolve(con, item: dict) -> dict:
    """Fill url/category/source/interview_id; returns what will be written."""
    a = dict(item)
    if not a.get("problem_name") or a.get("outcome") not in prep.OUTCOMES:
        raise ValueError(f"each attempt needs problem_name and outcome in {prep.OUTCOMES}: {item!r}")
    if not a.get("problem_url"):
        hit = lookup_problem(con, a["problem_name"])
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
        feedback = c.get("feedback", "")
        if c.get("next_drill"):
            feedback += f"\n\nNext drill: {c['next_drill']}"
        prep.save_coaching(con, attempt_id, feedback, c.get("gap_tags", []),
                           c.get("takeaway") or a.get("takeaway", ""))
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
    prep.init_prep_tables(con)  # safe on a DB the dashboard hasn't opened yet

    resolved = [resolve(con, it) for it in items]  # validate everything before writing anything
    results = []
    for a in resolved:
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
