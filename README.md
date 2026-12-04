# Problem Tracker

A personal tracker for coding interview practice. It keeps a record of the problems you have solved (including ones synced from LeetCode), schedules when to revisit each one using SM-2 spaced repetition, shows your progress on a dashboard, and emails you a daily list of what to review.

## Features

- **Problem log**: record each problem you solve, with notes on how it went.
- **LeetCode sync**: pull solved problems from LeetCode instead of entering them by hand, with a script to remove duplicates.
- **Spaced repetition**: reviews are scheduled with the SM-2 algorithm, so problems you struggle with come back sooner and ones you know well come back later.
- **Dashboard**: a view of your progress and what is due.
- **Daily email**: a summary of the problems due for review, sent on a schedule.
- **Interview prep notes**: write-ups and study material in the `Interview Prep` and `docs` folders.

## Interview prep (Phase 1)

The dashboard is now an interview-prep home, not only a review queue. Three new tabs come first:

- **🌙 Tonight**: your next interview and countdown, the two habits to work on (from the gaps you've tagged in the last 2 weeks), recent takeaways, untried problems in the interview's likely topics, and spaced-repetition reviews weighted toward those topics.
- **📝 Practice Log**: log each problem you work on (approach, minutes, hints, bugs, code, gap tags, takeaway). Problems with a link are also recorded as a review, so the queue stays in sync. Each attempt can be reviewed by the Claude coach.
- **📅 Interviews**: add interviews by hand or import them from Google Calendar, and set each one's likely topics, which steer the Tonight tab.

### Claude coach

The coach reads an attempt and returns gap tags, a one-line takeaway, feedback and a drill for the next night.

- **In-app**: `export ANTHROPIC_API_KEY=...` before `streamlit run dashboard.py`, then click "Coach this attempt". The model defaults to `claude-sonnet-5-5`; override with `PREP_COACH_MODEL`.
- **Without an API key**: turn on "Export for Claude chat" on an attempt, paste the prompt into Claude, and paste the JSON reply back.

### Calendar import

In Google Calendar, go to Settings → your calendar → Integrate calendar → "Secret address in iCal format". Paste it into the Interviews tab or set `PREP_CALENDAR_ICS_URL`. Only events with words like interview, screen, onsite or recruiter in the title are imported. Re-importing updates times and titles without overwriting topics or notes you've set in the app. Keep this URL private, since anyone with it can read the calendar.

### New files

| File | Purpose |
| --- | --- |
| `prep.py` | Attempts, interviews and nightly-plan logic (no UI) |
| `coach.py` | Claude coach prompt, API call and reply parsing |
| `calendar_ics.py` | iCal feed parsing and interview import |
| `test_prep.py` | Tests for the three files above |

## Project layout

| File | Purpose |
| --- | --- |
| `tracker.py` | Main tracker: stores and updates your problems |
| `sm2.py` | SM-2 spaced repetition scheduling |
| `sm2_vs_heuristic_demo.py` | Demo comparing SM-2 against a simpler scheduling heuristic |
| `dashboard.py` | Progress dashboard |
| `send_daily_email.py` | Builds and sends the daily review email |
| `com.problemtracker.dailyemail.plist` | macOS `launchd` job that runs the daily email |
| `dedupe_leetcode_duplicates.py` | Removes duplicate problems created by LeetCode syncs |
| `migrate_to_unified_db.py` | One-time migration to the unified database |
| `test_dashboard.py`, `test_leetcode_sync.py` | Tests |
| `Interview Prep/`, `docs/` | Notes and documentation |
| `requirements.txt` | Python dependencies |

## Setup

Requires Python 3.

```bash
git clone https://github.com/skifast/problem-tracker.git
cd problem-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

<!-- TODO: confirm each command below against the code before publishing. -->

Run the tracker:

```bash
python3 tracker.py
```

Open the dashboard:

```bash
python3 dashboard.py
```

Send the review email by hand:

```bash
python3 send_daily_email.py
```

### Daily email on a schedule (macOS)

`com.problemtracker.dailyemail.plist` is a `launchd` job that runs the email script every day. To turn it on:

1. Open the plist and change any paths in it to where you cloned the project.
2. Copy it into place and load it:

```bash
cp com.problemtracker.dailyemail.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.problemtracker.dailyemail.plist
```

To stop it, run `launchctl unload` on the same path.

<!-- TODO: add how the email account/credentials are configured (env vars or a config file). Do not commit passwords. -->

## How scheduling works

Each time you review a problem you rate how well you remembered it. SM-2 uses that rating to pick the next review date: a good result stretches the gap between reviews, and a poor one resets it so the problem comes back soon. `sm2_vs_heuristic_demo.py` shows how this compares with a fixed-interval approach.

## Tests

```bash
python3 -m pytest
```

<!-- TODO: confirm pytest is the runner (the test files may use unittest). -->

## License

<!-- TODO: add a license, or delete this section. -->
