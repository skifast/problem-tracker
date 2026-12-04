#!/bin/zsh
# Double-click to scrape NeetCode/LeetCode into problems.db. tracker.py attaches
# to Chrome's debugging port 9222, using the logged-in profile from the README.
cd "${0:A:h}" || exit 1
echo "Problem Tracker scan: getting ready..."
source ./launcher_env.sh

CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE="$HOME/chrome-debug-profile"   # same profile the README uses, so logins carry over

if ! curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version; then
    echo "Opening Chrome for the scan..."
    "$CHROME" --remote-debugging-port=9222 --user-data-dir="$PROFILE" \
        https://neetcode.io/practice >/dev/null 2>&1 &
    for i in {1..15}; do   # wait up to 15 s for the port
        curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version && break
        sleep 1
    done
fi
if ! curl -s --max-time 2 -o /dev/null http://localhost:9222/json/version; then
    echo "Couldn't reach Chrome on port 9222. Quit the scan Chrome window and try again."
    read -k1 "?Press any key to close."; exit 1
fi

echo ""
echo "Check the Chrome window is logged into NeetCode and LeetCode."
read "?Press Enter to start the scan..."
"$PY" tracker.py
status=$?
echo ""
[ $status -eq 0 ] && echo "Scan finished." || echo "Scan failed (exit code $status). Copy the error above if you want help."
read -k1 "?Press any key to close."
