#!/bin/sh
# Mod+Shift+T shows the time remaining. Press it again while the popup is visible to reset.
#SECS=330
SECS=1200

script_dir=$(dirname -- "$(readlink -f -- "$0")")
exec /usr/bin/python3 "$script_dir/timer.py" "$SECS" "$@"
