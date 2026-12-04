#!/bin/bash
# Shared helpers for the AeroSpace helper scripts in this folder. Source it; never run it:
#   . "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh" || exit 0
# Written for macOS /bin/bash 3.2 (no timeout, no associative arrays).

# Path of the aerospace CLI, or nothing (callers decide whether that is fatal).
ae_find_aero() {
    local c
    for c in /usr/local/bin/aerospace /opt/homebrew/bin/aerospace; do
        if [ -x "$c" ]; then echo "$c"; return 0; fi
    done
    command -v aerospace 2>/dev/null
}

# A failure from a helper a hotkey started (exec-and-forget) goes nowhere: tell James instead.
ae_notify() { # ae_notify <message> [title]
    /usr/bin/osascript -e 'on run argv' \
        -e 'display notification (item 1 of argv) with title (item 2 of argv)' \
        -e 'end run' "$1" "${2:-AeroSpace}" >/dev/null 2>&1 || true
}

# mkdir lock. ae_lock <dir> [retries]: 0 retries tries once (a second key press does nothing);
# N retries waits up to N * 0.1 s. A lock older than a minute is stale and is taken over.
# Releases itself when the script exits.
ae_lock() {
    local dir="$1" tries="${2:-0}" i=0 stale=0
    while ! mkdir "$dir" 2>/dev/null; do
        if [ -n "$(find "$dir" -maxdepth 0 -mmin +1 2>/dev/null)" ]; then
            rmdir "$dir" 2>/dev/null
            stale=$((stale + 1)); [ "$stale" -gt 3 ] && return 1
            continue
        fi
        [ "$i" -ge "$tries" ] && return 1
        i=$((i + 1)); sleep 0.1
    done
    AE_LOCK_DIR="$dir"
    trap 'rmdir "$AE_LOCK_DIR" 2>/dev/null' EXIT
}
