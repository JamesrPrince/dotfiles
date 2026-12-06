#!/bin/bash
# The "health" item. Reads health.json only (written by a local job; this file holds no source names).
#   health.sh                 redraw the dot and count (timer, wake)
#   health.sh ack <item>      acknowledge a row through the local wrapper, then redraw
# Events: mouse.entered opens the popup of reds, mouse.exited.global closes it, mouse.clicked opens the note.
# A card older than 45 minutes (three pulses) is shown as unknown, never green.

export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
source "$HOME/.config/sketchybar/colors.sh"
source "$HOME/.config/sketchybar/plugins/style.sh"
DIR="${ICOR_HEALTH_DIR:-$HOME/.local/share/icor}"
J="$DIR/health.json"
NAME=${NAME:-health}
PLUGIN_DIR="$HOME/.config/sketchybar/plugins"   # not exported by sketchybar to plugins

case "$SENDER" in
  mouse.exited.global) sketchybar --set health popup.drawing=off; exit 0 ;;
  mouse.clicked)
    URL=$(jq -r '.note_url // empty' "$J" 2>/dev/null)
    [ -n "$URL" ] && open "$URL"
    exit 0 ;;
esac

if [ "$1" = ack ]; then
  [ -x "$DIR/health-ack" ] && "$DIR/health-ack" "$2" >/dev/null 2>&1
  sketchybar --trigger system_woke   # redraw from the refreshed card
  exit 0
fi

state=unknown; count=""; age=999999
if [ -r "$J" ]; then
  state=$(jq -r '.state // "unknown"' "$J" 2>/dev/null)
  count=$(jq -r '.count // 0' "$J" 2>/dev/null)
  gen=$(jq -r '.generated // empty' "$J" 2>/dev/null)
  [ -n "$gen" ] && g=$(date -j -u -f "%Y-%m-%dT%H:%M:%SZ" "$gen" +%s 2>/dev/null) && age=$(( $(date +%s) - g ))
fi
[ "$age" -gt 2700 ] && state=unknown

case $state in
  ok)        col=$GREEN;  lbl="" ;;
  attention) col=$YELLOW; lbl="$count" ;;
  broken)    col=$RED;    lbl="$count" ;;
  *)         col=$GREY;   lbl="?" ;;
esac
[ "$count" = 0 ] && lbl=""
if [ -f "${TMPDIR:-/tmp}/sketchybar_zen" ]; then sketchybar --set health drawing=off; exit 0; fi
if [ -n "$lbl" ]; then L=on; else L=off; fi
sketchybar --set health drawing=on icon.color=$col label="$lbl" label.color=$col label.drawing=$L

# Popup rows: rebuilt on hover and on the timer while it is open
POP=$(sketchybar --query health | jq -r '.popup.drawing')
if [ "$SENDER" = mouse.entered ] || [ "$POP" = on ]; then
  args=(--remove '/health\.row\..*/')
  i=0
  # One row = the item name (icon, state colour, fixed width) + a muted reason, time and muted "ack" label (acked rows are not listed).
  # A popup row cannot hold separate columns, so the label is clipped at a fixed width: the popup stays
  # about 420 pt wide. The reason arrives already cut at a word boundary (.short in health.json).
  add_row() { # add_row <icon text> <icon colour> <label> [click]
    i=$((i + 1))
    args+=(--add item health.row.$i popup.health
           --set health.row.$i icon="$1" icon.color=$2 icon.width=145 icon.font="$TEXT_FONT:Bold:12.0"
                               label="$3" label.color=$GREY label.width=300 label.align=left
                               label.font="$TEXT_FONT:Regular:12.0" padding_left=8 padding_right=12
                               background.drawing=off ${4:+click_script="$4"})
  }
  if [ "$age" -gt 2700 ]; then
    add_row "Health card" $GREY "stale or missing"
  else
    add_row "$(jq -r '.headline // "Health"' "$J")" $col ""
    today=$(date +%Y-%m-%d)
    while IFS=$'\t' read -r st name why asof; do
      case $st in broken) c=$RED ;; attention) c=$YELLOW ;; *) c=$GREY ;; esac
      t=""
      if [ -n "$asof" ] && e=$(TZ=UTC date -j -f "%Y-%m-%dT%H:%M:%SZ" "$asof" +%s 2>/dev/null); then
        if [ "$(date -r "$e" +%Y-%m-%d)" = "$today" ]; then t=$(date -r "$e" "+%H:%M"); else t=$(date -r "$e" "+%-d %b %H:%M"); fi
      fi
      add_row "$name" $c "$t  ack  $why" "$PLUGIN_DIR/health.sh ack '$name'"
    done < <(jq -r '.items[] | select(.state != "ok" and (.acked | not)) |
                    [.state, .name, (.short // (.why | .[0:24])), (.as_of // "")] | @tsv' "$J" 2>/dev/null | head -12)
    add_row "Acknowledge" $GREY "click a row"
  fi
  sketchybar "${args[@]}" >/dev/null 2>&1
  [ "$SENDER" = mouse.entered ] && "$HOME/.config/sketchybar/plugins/popup.sh" health on
fi
exit 0
