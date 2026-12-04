#!/bin/zsh
# Double-click to open the Interview Prep dashboard.
# Works from a Desktop shortcut (symlink): ${0:A:h} resolves to the real project folder.

cd "${0:A:h}" || exit 1
echo "Problem Tracker: loading Python..."

# Load what the app needs without sourcing all of ~/.zshrc (which can stall
# in a non-interactive window): your mambaforge Python, then the API key line.
MAMBA="$HOME/Applications/mambaforge"
if [ -f "$MAMBA/etc/profile.d/conda.sh" ]; then
    source "$MAMBA/etc/profile.d/conda.sh" && conda activate base
else
    export PATH="$MAMBA/bin:$PATH"   # fallback if conda's shell hook isn't there
fi
eval "$(grep -E '^export (ANTHROPIC_API_KEY|PREP_COACH_MODEL|PREP_CALENDAR_ICS_URL)=' ~/.zshrc 2>/dev/null)"

# If the dashboard is already running, just open it instead of starting a second copy.
if curl -s --max-time 2 -o /dev/null http://localhost:8501; then
    echo "Dashboard already running, opening it."
    open http://localhost:8501
    exit 0
fi

[ -n "$ANTHROPIC_API_KEY" ] && echo "Coach: API key found." || echo "Coach: no API key (export mode only)."
echo "Starting the dashboard. Leave this window open; close it (or press Ctrl+C) to stop the app."
streamlit run dashboard.py
