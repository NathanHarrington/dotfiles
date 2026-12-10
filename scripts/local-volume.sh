#!/usr/bin/env bash

set -euo pipefail

usage() {
    printf 'Usage: %s {up|down|mute}\n' "$0"
    printf '\nAdjust the local default audio output by 1%% or toggle mute.\n'
}

if [[ $# -ne 1 ]]; then
    usage >&2
    exit 2
fi

case "$1" in
    up) adjustment=(set-sink-volume @DEFAULT_SINK@ +1%) ;;
    down) adjustment=(set-sink-volume @DEFAULT_SINK@ -1%) ;;
    mute) adjustment=(set-sink-mute @DEFAULT_SINK@ toggle) ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac

# Keep each adjustment, readback, and popup update together during key repeat.
umask 077
runtime_dir="${XDG_RUNTIME_DIR:-/run/user/$UID}"
if [[ ! -d $runtime_dir ]]; then
    runtime_dir="${XDG_CACHE_HOME:-$HOME/.cache}"
fi
state_dir="$runtime_dir/dotfiles-local-volume"
mkdir -p "$state_dir"
exec 9>"$state_dir/lock"
flock 9

state=$(
    set -e
    export LC_ALL=C XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$UID}"
    pactl "${adjustment[@]}"
    pactl get-sink-volume @DEFAULT_SINK@
    pactl get-sink-mute @DEFAULT_SINK@
)

if [[ $state =~ ([0-9]+)% ]]; then
    volume=$((10#${BASH_REMATCH[1]}))
else
    printf 'Cannot read local volume after adjusting it.\n' >&2
    exit 1
fi
if [[ $state =~ Mute:\ (yes|no) ]]; then
    mute=${BASH_REMATCH[1]}
else
    printf 'Cannot read local mute status after adjusting it.\n' >&2
    exit 1
fi

header="Local Volume: ${volume}%"
if [[ $mute == yes ]]; then
    header+=' (Muted)'
fi
if [[ -z ${DISPLAY:-} ]]; then
    printf '%s\n' "$header"
    exit 0
fi

# Prefer the system Python for the desktop's Cairo and GTK bindings.
python=python3
if [[ -x /usr/bin/python3 ]]; then
    python=/usr/bin/python3
fi
for program in dunst dbus-run-session "$python"; do
    if ! command -v "$program" >/dev/null 2>&1; then
        printf '%s\n' "$header"
        printf 'Volume popup needs %s installed locally.\n' "$program" >&2
        exit 0
    fi
done

script_dir="$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")"
if ! "$python" "$script_dir/local-volume/osd.py" "$state_dir" "$volume" "$mute" "$1" 9>&-; then
    printf '%s\n' "$header"
fi
