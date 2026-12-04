#!/bin/zsh
# Double-click to scrape NeetCode/LeetCode into problems.db.
# tracker.py attaches to a Chrome window on port 9222, so this opens one first,
# using its own Chrome profile so your NeetCode/LeetCode logins stick between runs.

cd "${0:A:h}" || exit 1
echo "Problem Tracker scan: loading Python..."

# Load what the app needs without sourcing all of ~/.zshrc (which can stall
# in a non-interactive window): your mambaforge Python, then the API key line.
MAMBA="$HOME/Applications/mambaforge"
if [ -f "$MAMBA/etc/profile.d/conda.sh" ]; then
    source "$MAMBA/etc/profile.d/conda.sh" && conda activate base
else
    export PATH="$MAMBA/bin:$PATH"   # fallback if conda's shell hook isn't there
fi
eval "$(grep -E '^export (ANTHROPIC_API_KEY|PREP_COACH_MODEL|PREP_CALENDAR_ICS_URL)=' ~/.zshrc 2>/dev/null)"

CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE="$HOME/.problem-tracker-chrome"   # separate from your normal Chrome profile

# Start the debuggable Chrome only if it isn't already running.
if ! curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version; then
    echo "Opening Chrome for the scan..."
    "$CHROME" --remote-debugging-port=9222 --user-data-dir="$PROFILE" \
        https://neetcode.io/practice https://leetcode.com >/dev/null 2>&1 &
    # Wait up to 15 seconds for Chrome to accept connections.
    for i in {1..15}; do
        curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version && break
        sleep 1
    done
fi

if ! curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version; then
    echo "Couldn't reach Chrome on port 9222. Quit Chrome completely and try again."
    read -k1 "?Press any key to close."
    exit 1
fi

echo ""
echo "In the Chrome window that opened, make sure you're logged into NeetCode and LeetCode."
echo "(First time only: log in to both. After that they stay logged in.)"
read "?Press Enter to start the scan..."

python tracker.py
status=$?

echo ""
if [ $status -eq 0 ]; then
    echo "Scan finished. You can close the scan Chrome window."
else
    echo "Scan failed (exit code $status). Copy the error above if you want help."
fi
read -k1 "?Press any key to close."
