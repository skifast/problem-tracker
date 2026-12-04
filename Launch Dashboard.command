#!/bin/zsh
# Double-click to open the dashboard. ${0:A:h} is this file's real folder,
# so Desktop shortcuts that point here work too.
cd "${0:A:h}" || exit 1
echo "Problem Tracker: getting ready..."
source ./launcher_env.sh

# Already running? Just open it instead of starting a second copy.
if curl -s --max-time 2 -o /dev/null http://localhost:8501; then
    echo "Dashboard already running, opening it."
    open http://localhost:8501
    exit 0
fi

[ -n "$ANTHROPIC_API_KEY" ] && echo "Coach: API key found." || echo "Coach: no API key in ~/.zshrc (copy-to-chat export still works)."
echo "Starting the dashboard. Leave this window open; close it (or press Ctrl+C) to stop the app."
"$PY" -m streamlit run dashboard.py
