#!/bin/bash
# mode-fallback.sh <mode> <seconds>: fall back to the main mode after <seconds> if <mode> is
# still on, so a stray tap never leaves alt-hjkl and the rest dead (launch 3 s, service 5 s).
# Each call writes a token first; a later mode entry overwrites it, so an older timer finds a
# foreign token and does nothing instead of cutting the newer mode short.
set -u
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh" || exit 0
AERO="$(ae_find_aero)"; [ -n "$AERO" ] || exit 0
mode="${1:-}"; secs="${2:-3}"
[ -n "$mode" ] || exit 2
STATE="${AEROSPACE_LAYOUT_STATE:-$HOME/.local/state/aerospace-layouts}"
mkdir -p "$STATE" 2>/dev/null
TOKEN="$STATE/.mode-fallback"
mine="$$.$RANDOM"
echo "$mine" > "$TOKEN"
sleep "$secs"
[ "$(cat "$TOKEN" 2>/dev/null)" = "$mine" ] || exit 0
[ "$("$AERO" list-modes --current 2>/dev/null)" = "$mode" ] && "$AERO" mode main
exit 0
