#!/bin/zsh
# Double-click (or run) once to put the ski-club icons on the launchers:
# the .command files in the project folder and the shortcuts on your Desktop.
# Uses macOS's own NSWorkspace API through osascript, so nothing to install.

ICONS="${0:A:h}"            # this icons/ folder
PROJECT="${ICONS:h}"        # the project folder

set_icon() {  # set_icon <png> <file>
    [ -e "$2" ] || return 0
    osascript -l JavaScript -e '
        ObjC.import("AppKit");
        function run(argv) {
            const img = $.NSImage.alloc.initWithContentsOfFile(argv[0]);
            return $.NSWorkspace.sharedWorkspace.setIconForFileOptions(img, argv[1], 0) ? "ok" : "failed";
        }' "$1" "$2" | sed "s|^|$(basename "$2"): |"
}

for target in "$PROJECT/Launch Dashboard.command" "$HOME/Desktop/Launch Dashboard.command"; do
    set_icon "$ICONS/launch-dashboard.png" "$target"
done
for target in "$PROJECT/Run Tracker Scan.command" "$HOME/Desktop/Run Tracker Scan.command"; do
    set_icon "$ICONS/run-tracker-scan.png" "$target"
done
echo "Done. If Finder still shows the old icon, it updates within a few seconds."
