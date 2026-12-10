#!/usr/bin/env bash

set -euo pipefail

usage() {
    printf 'Usage: %s {up|down|mute}\n' "$0"
    printf '\nAdjust the local default audio output by 1%% or toggle mute.\n'
}

volume_osd_ready() {
    IFS= read -r osd_address 2>/dev/null < "$address_file" || return 1
    [[ $osd_address == unix:* ]] || return 1
    [[ $(gdbus call --address "$osd_address" \
        --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.NameHasOwner org.freedesktop.Notifications \
        2>/dev/null) == '(true,)' ]]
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

# Keep each adjustment and its readback together during key repeat.
umask 077
state_dir="${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/dotfiles-local-volume-$UID"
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
for program in dunst dbus-run-session gdbus "$python"; do
    if ! command -v "$program" >/dev/null 2>&1; then
        printf '%s\n' "$header"
        printf 'Volume popup needs %s installed locally.\n' "$program" >&2
        exit 0
    fi
done

script_dir="$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")"
osd_dir="$script_dir/local-volume"
config="$osd_dir/dunstrc"
address_file="$state_dir/dbus-address"

# A private bus keeps the meter independent of desktop notifications.
if ! volume_osd_ready; then
    : > "$address_file"
    dbus-run-session -- bash -c '
        printf "%s\n" "$DBUS_SESSION_BUS_ADDRESS" > "$1"
        exec dunst --config "$2"
    ' volume-osd "$address_file" "$config" \
        </dev/null >>"$state_dir/dunst.log" 2>&1 9>&- &
    launcher_pid=$!
    for ((attempt=0; attempt<100; attempt++)); do
        if volume_osd_ready; then break; fi
        if ! kill -0 "$launcher_pid" 2>/dev/null; then break; fi
        sleep 0.02
    done
    if ! volume_osd_ready; then
        printf 'Cannot start the volume popup. See %s/dunst.log.\n' "$state_dir" >&2
        exit 1
    fi
fi

DBUS_SESSION_BUS_ADDRESS="$osd_address" "$python" \
    "$osd_dir/osd.py" "$config" "$state_dir" "$volume" "$mute" "$1"
