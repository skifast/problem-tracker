"""Claude coach: reviews one practice attempt and tags what went wrong.

Two ways to use it:
  1. In-app: set ANTHROPIC_API_KEY (and optionally PREP_COACH_MODEL) and click
     "Coach this attempt". Costs a few cents per review.
  2. Export: build_coach_prompt() gives the same prompt as plain text to paste
     into a Claude chat. Paste the JSON reply back into the app to save it.
"""

import json
import os
import re
from typing import Optional

from prep import GAP_TAGS

DEFAULT_MODEL = "claude-sonnet-5-5"

SYSTEM = (
    "You are a coding-interview coach for a software engineer preparing for "
    "backend and distributed-systems interviews. Her known pattern: she usually "
    "finds the right idea, but loses time or correctness carrying it to a complete "
    "implementation (edge cases, loop and index bugs, data structure choice). "
    "Be direct and specific. Use plain language. No praise padding."
)


def build_coach_prompt(attempt: dict, recent_gaps: Optional[dict] = None,
                       next_interview: Optional[dict] = None) -> str:
    """Plain-text prompt. Used as the API user message and as the export text."""
    # Drop NaN/None values (pandas rows) so they never print as "nan".
    attempt = {k: v for k, v in attempt.items() if v is not None and not (isinstance(v, float) and v != v)}
    lines = [
        "Review this practice attempt.",
        "",
        f"Problem: {attempt.get('problem_name', '')}",
    ]
    if attempt.get("problem_url"):
        lines.append(f"Link: {attempt['problem_url']}")
    if attempt.get("category"):
        lines.append(f"Pattern: {attempt['category']}")
    lines += [
        f"Outcome: {attempt.get('outcome', '')}",
        f"Minutes: {attempt.get('minutes') if attempt.get('minutes') is not None else 'not recorded'}",
        f"Hints used: {attempt.get('hints', 0)}",
    ]
    # Only include sections she actually filled in, so the prompt stays short.
    for label, key in [("My approach", "approach"), ("Bugs I hit", "bugs"),
                       ("Notes", "notes"), ("My code", "code")]:
        val = (attempt.get(key) or "").strip()
        if val:
            fence = "```" if key == "code" else ""
            lines += ["", f"{label}:", f"{fence}\n{val}\n{fence}" if fence else val]
    if recent_gaps:
        top = ", ".join(f"{k} ({v})" for k, v in list(recent_gaps.items())[:4])
        lines += ["", f"Gaps tagged in the last two weeks: {top}"]
    if next_interview:
        lines += ["", f"Next interview: {next_interview.get('title', '')} on "
                      f"{str(next_interview.get('scheduled_at', ''))[:10]}"
                      + (f", likely topics: {next_interview['likely_topics']}"
                         if next_interview.get("likely_topics") else "")]
    lines += [
        "",
        "Reply with only a JSON object with these keys:",
        f'  "gap_tags": a list chosen only from {json.dumps(GAP_TAGS)} (0-3 items, most important first)',
        '  "takeaway": one sentence I should remember next time I see this pattern',
        '  "feedback": 3-6 short sentences: what went well, the specific thing that cost time or '
        "correctness, and how the solution's edge cases and complexity hold up (point at lines of my code if given)",
        '  "next_drill": one concrete exercise for tomorrow night, ideally a named LeetCode/NeetCode problem',
    ]
    return "\n".join(lines)


def parse_coach_reply(text: str) -> dict:
    """Pull the JSON object out of a reply, tolerating code fences or a
    sentence before it (common when pasting back from a chat)."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError("No JSON object found in the coach reply")
    data = json.loads(m.group(0))
    tags = [t for t in data.get("gap_tags", []) if t in GAP_TAGS]  # drop invented tags
    return {
        "gap_tags": tags,
        "takeaway": str(data.get("takeaway", "")).strip(),
        "feedback": str(data.get("feedback", "")).strip(),
        "next_drill": str(data.get("next_drill", "")).strip(),
    }


def format_feedback(parsed: dict) -> str:
    """What gets stored in attempts.coach_feedback."""
    out = parsed["feedback"]
    if parsed.get("next_drill"):
        out += f"\n\nNext drill: {parsed['next_drill']}"
    return out


def api_available() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def coach_attempt(attempt: dict, recent_gaps: Optional[dict] = None,
                  next_interview: Optional[dict] = None, client=None) -> dict:
    """Call Claude and return the parsed review. `client` is injectable for tests."""
    if client is None:
        import anthropic
        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    resp = client.messages.create(
        model=os.environ.get("PREP_COACH_MODEL", DEFAULT_MODEL),
        max_tokens=800,
        system=SYSTEM,
        messages=[{"role": "user", "content": build_coach_prompt(attempt, recent_gaps, next_interview)}],
    )
    text = "".join(getattr(b, "text", "") for b in resp.content)
    return parse_coach_reply(text)
