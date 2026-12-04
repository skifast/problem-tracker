"""Build design_content.json from a local clone of Grokking System Design.

    git clone --depth 1 https://github.com/design-gurus/grokking-system-design /tmp/gsd
    python3 scripts/import_grokking.py /tmp/gsd

Content adapted from Grokking System Design
(https://github.com/design-gurus/grokking-system-design) by DesignGurus.io,
licensed under CC BY 4.0. Changes: titles, one-line summaries, question
metadata, company signature questions and roadmap steps are extracted into
structured JSON; the full pages stay on GitHub and are linked, not copied.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

LINK = re.compile(r"\[([^\]]+)\]\(\.\./(patterns|questions|deep-dives|cheat-sheets|companies)/([a-z0-9-]+)\.md\)")
SKIP_SECTION = re.compile(
    r"tips|go deeper|skip|covers|leaves out|mistakes|fall behind|miss a week|who this is not|"
    r"night before|hour before|unfamiliar|differ|how to spend|what every plan|beyond the design|"
    r"what changed|rhythm", re.I)
KINDS = {"patterns": "pattern", "questions": "question", "deep-dives": "deep_dive",
         "cheat-sheets": "cheat_sheet", "companies": "company"}


def title_and_summary(path: Path):
    lines = path.read_text().splitlines()
    title = next((l[2:].strip() for l in lines if l.startswith("# ")), path.stem)
    summary = next((l[1:].strip() for l in lines if l.startswith(">")), "")
    return title, summary


def links(text: str) -> list:
    seen, out = set(), []
    for _, folder, slug in LINK.findall(text):
        key = (KINDS[folder], slug)
        if key not in seen:
            seen.add(key)
            out.append({"kind": key[0], "slug": slug})
    return out


def section_list(md: str, heading: str) -> list:
    m = re.search(rf"^## {heading}\s*\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    if not m:
        return []
    return [re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", l[2:]).strip()
            for l in m.group(1).splitlines() if l.startswith("- ")]


def parse_question_index(root: Path) -> dict:
    """Difficulty, key idea and section from questions/README.md tables."""
    meta, section = {}, ""
    for line in (root / "questions/README.md").read_text().splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        m = re.match(r"\|\s*\[[^\]]+\]\(([a-z0-9-]+)\.md\)\s*\|(.*)", line)
        if m:
            cells = [c.strip() for c in m.group(2).split("|") if c.strip()]
            diff = cells[0] if cells and cells[0] in ("Easy", "Medium", "Hard") else None
            key = cells[1] if diff and len(cells) > 1 else (cells[0] if cells else "")
            meta[m.group(1)] = {"difficulty": diff, "key": key, "section": section}
    return meta


def parse_roadmap(path: Path) -> dict:
    md = path.read_text()
    title, summary = title_and_summary(path)
    steps = []
    # Split at H2/H3; table rows become one step each (day plans).
    for m in re.finditer(r"^(#{2,3}) (.+?)\n(.*?)(?=^#{2,3} |\Z)", md, re.S | re.M):
        heading, body = m.group(2).strip(), m.group(3)
        if SKIP_SECTION.search(heading):
            continue
        done = re.search(r"\*\*You are done[^*]*\*\*\s*([^\n]+)", body)
        done_when = (re.search(r"\*\*(You are done[^*]*)\*\*", body).group(1) + " " + done.group(1)) if done else ""
        rows = re.findall(r"^\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*$", body, re.M)
        if rows:
            for day, focus in rows:
                if links(focus) or "mock" in focus.lower() or "review" in focus.lower():
                    steps.append({"title": f"{heading}: day {day}",
                                  "focus": re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", focus),
                                  "items": links(focus), "done_when": ""})
            if done_when and steps:
                steps[-1]["done_when"] = done_when
        elif links(body):
            steps.append({"title": heading, "focus": "", "items": links(body), "done_when": done_when})
    return {"slug": path.stem, "title": title, "summary": summary, "steps": steps}


def main(root: str, out: str = "design_content.json"):
    r = Path(root)
    commit = subprocess.run(["git", "-C", root, "log", "-1", "--format=%H %cs"],
                            capture_output=True, text=True).stdout.split()
    content = {
        "source": {
            "repo": "https://github.com/design-gurus/grokking-system-design",
            "commit": commit[0] if commit else "", "date": commit[1] if len(commit) > 1 else "",
            "attribution": "Adapted from Grokking System Design by DesignGurus.io, licensed under CC BY 4.0. "
                           "Titles, summaries and plan steps extracted into JSON; full pages linked on GitHub.",
        },
        "framework": [], "patterns": {}, "questions": {}, "deep_dives": {}, "cheat_sheets": {},
        "companies": {}, "roadmaps": [],
    }
    for line in (r / "cheat-sheets/interview-framework.md").read_text().splitlines():
        m = re.match(r"\|\s*(\d)\. (.+?)\s*\|\s*(.+?)\s*\|\s*(\d+) min\s*\|", line)
        if m:
            content["framework"].append({"step": int(m.group(1)), "name": m.group(2),
                                         "what": m.group(3), "minutes": int(m.group(4))})
    for folder, key in [("patterns", "patterns"), ("deep-dives", "deep_dives"), ("cheat-sheets", "cheat_sheets")]:
        for p in sorted((r / folder).glob("*.md")):
            if p.stem in ("README", "_template"):
                continue
            t, s = title_and_summary(p)
            content[key][p.stem] = {"title": t, "summary": s}
    qmeta = parse_question_index(r)
    for p in sorted((r / "questions").glob("design-*.md")):
        t, s = title_and_summary(p)
        content["questions"][p.stem] = {
            "title": t, "summary": s, **qmeta.get(p.stem, {"difficulty": None, "key": "", "section": ""}),
            "patterns": [l["slug"] for l in links(p.read_text()) if l["kind"] == "pattern"],
        }
    for p in sorted((r / "companies").glob("*.md")):
        if p.stem == "README":
            continue
        md = p.read_text()
        t, _ = title_and_summary(p)
        content["companies"][p.stem] = {
            "title": t.split(":")[0], "signature": section_list(md, "Signature questions"),
            "probes": section_list(md, "What interviewers probe"),
            "questions": [l["slug"] for l in links(md) if l["kind"] == "question"],
        }
    for p in sorted((r / "roadmaps").glob("*.md")):
        if p.stem != "README":
            content["roadmaps"].append(parse_roadmap(p))
    Path(out).write_text(json.dumps(content, indent=1) + "\n")
    print(f"{len(content['patterns'])} patterns, {len(content['questions'])} questions, "
          f"{len(content['deep_dives'])} deep dives, {len(content['roadmaps'])} roadmaps -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
