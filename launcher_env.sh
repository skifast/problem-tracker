# Shared setup for the .command launchers (sourced, not run directly).
# Makes sure the project's own venv exists (README: "Use venv/bin/python for
# everything"), creating it on first run, and loads the API key from ~/.zshrc
# without sourcing all of ~/.zshrc (that can stall in a double-clicked window).

PY="$PWD/venv/bin/python"

# Python 3.11+ is required (pandas 3). Try common install locations, newest first.
find_python() {
    local c v
    for c in /opt/homebrew/bin/python3.1{4,3,2,1} /usr/local/bin/python3.1{4,3,2,1} \
             /Library/Frameworks/Python.framework/Versions/3.1{4,3,2,1}/bin/python3 \
             "$HOME/.homebrew/bin/python3" /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
        [ -x "$c" ] || continue
        v=$("$c" -c 'import sys; print(sys.version_info >= (3, 11))' 2>/dev/null)
        [ "$v" = "True" ] && { echo "$c"; return 0; }
    done
    return 1
}

if [ ! -x "$PY" ]; then
    echo "First run: creating the project's Python environment (a few minutes, once)..."
    if base=$(find_python); then
        echo "Using $base"
        "$base" -m venv venv || exit 1
    elif [ -x "$HOME/Applications/mambaforge/bin/conda" ]; then
        # No 3.11+ Python installed: let your mambaforge make one inside ./venv.
        echo "No Python 3.11+ found; creating one with mambaforge..."
        "$HOME/Applications/mambaforge/bin/conda" create -y -q -p "$PWD/venv" python=3.12 pip || exit 1
    else
        echo "Need Python 3.11 or newer. Install it from python.org, then double-click again."
        read -k1 "?Press any key to close."; exit 1
    fi
    "$PY" -m pip install -q --upgrade pip
    "$PY" -m pip install -q -r requirements.txt || { read -k1 "?pip install failed. Press any key to close."; exit 1; }
    "$PY" -m playwright install chromium >/dev/null 2>&1   # only the scanner needs it
    echo "Environment ready."
fi

# Only these lines are read from ~/.zshrc.
eval "$(grep -E '^export (ANTHROPIC_API_KEY|COACH_MODEL|PREP_CALENDAR_ICS_URL)=' ~/.zshrc 2>/dev/null)"
