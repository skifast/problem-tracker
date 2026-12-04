#!/bin/zsh
# Double-click to open the Interview Prep dashboard.
# Works from a Desktop shortcut (symlink): ${0:A:h} resolves to the real project folder.

cd "${0:A:h}" || exit 1

# Load your shell setup: conda/mamba (for streamlit) and ANTHROPIC_API_KEY (for the coach).
source ~/.zshrc 2>/dev/null

# If the dashboard is already running, just open it instead of starting a second copy.
if curl -s -o /dev/null http://localhost:8501; then
    echo "Dashboard already running, opening it."
    open http://localhost:8501
    exit 0
fi

echo "Starting the dashboard. Leave this window open; close it (or press Ctrl+C) to stop the app."
streamlit run dashboard.py
