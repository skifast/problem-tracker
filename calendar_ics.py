"""Import interviews from a calendar's iCal (.ics) feed.

Google Calendar: Settings -> your calendar -> "Secret address in iCal format".
Put that URL in the PREP_CALENDAR_ICS_URL environment variable (don't commit it;
anyone with the link can read the calendar), or paste it into the Interviews tab.

Only events whose title matches INTERVIEW_KEYWORDS are imported. Re-importing
updates events in place (matched on the calendar UID) and never touches
fields you've edited in the app, like likely topics or notes.
"""

import re
import urllib.request
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

INTERVIEW_KEYWORDS = re.compile(
    r"interview|screen|onsite|on-site|phone call with|recruiter|technical|system design|superday|final round",
    re.IGNORECASE,
)


def _unfold(text: str) -> list:
    """iCal wraps long lines; a line starting with space/tab continues the previous one."""
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _parse_dt(params: str, value: str, local_tz: Optional[ZoneInfo]) -> Optional[str]:
    """Return a naive local ISO timestamp, or None if unparseable."""
    value = value.strip()
    try:
        if "VALUE=DATE" in params or len(value) == 8:          # all-day event
            return datetime.strptime(value[:8], "%Y%m%d").isoformat()
        if value.endswith("Z"):                                  # UTC
            dt = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC"))
            return dt.astimezone(local_tz).replace(tzinfo=None).isoformat()
        dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
        m = re.search(r"TZID=([^;:]+)", params)
        if m:                                                    # named zone -> convert to local
            try:
                dt = dt.replace(tzinfo=ZoneInfo(m.group(1)))
                return dt.astimezone(local_tz).replace(tzinfo=None).isoformat()
            except Exception:
                pass
        return dt.isoformat()                                    # floating time, take as-is
    except ValueError:
        return None


def parse_ics(text: str, local_tz: Optional[ZoneInfo] = None) -> list:
    """All VEVENTs as dicts: uid, summary, description, start (local ISO), status."""
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT":
            if cur is not None and cur.get("start") and cur.get("summary"):
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            head, value = line.split(":", 1)
            name, _, params = head.partition(";")
            if name == "UID":
                cur["uid"] = value.strip()
            elif name == "SUMMARY":
                cur["summary"] = _unescape(value).strip()
            elif name == "DESCRIPTION":
                cur["description"] = _unescape(value).strip()
            elif name == "STATUS":
                cur["status"] = value.strip().upper()
            elif name == "DTSTART":
                cur["start"] = _parse_dt(params, value, local_tz)
    return events


def interview_events(events: list, since: Optional[datetime] = None) -> list:
    since = since or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for e in events:
        if e.get("status") == "CANCELLED":
            continue
        if not INTERVIEW_KEYWORDS.search(e["summary"]):
            continue
        if datetime.fromisoformat(e["start"]) < since:
            continue
        out.append(e)
    return out


def import_events(con, events: list) -> tuple:
    """Upsert into interviews. Returns (added, updated). Only title and time
    are refreshed on update, so in-app edits survive re-imports."""
    added = updated = 0
    for e in events:
        uid = e.get("uid") or f"{e['summary']}@{e['start']}"
        row = con.execute("SELECT id FROM interviews WHERE external_id=?", (uid,)).fetchone()
        if row:
            con.execute("UPDATE interviews SET title=?, scheduled_at=? WHERE id=?",
                        (e["summary"], e["start"], row[0]))
            updated += 1
        else:
            con.execute(
                """INSERT INTO interviews (title, scheduled_at, notes, source, external_id)
                   VALUES (?,?,?,'ics',?)""",
                (e["summary"], e["start"], e.get("description", "")[:2000], uid),
            )
            added += 1
    con.commit()
    return added, updated


def fetch_ics(url: str, timeout: int = 20) -> str:
    if not url.startswith("https://"):
        raise ValueError("Calendar URL must start with https://")
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def sync_from_url(con, url: str) -> tuple:
    return import_events(con, interview_events(parse_ics(fetch_ics(url))))
