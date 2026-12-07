#!/bin/bash
# The clock, direction C "Desk". Runs on calendar_tick (the ticker in clock_lib.py, exactly at :00),
# on wake, and as a slow fallback poll. The engine (clock_lib.py) does the work; this only applies
# its answer to five items:
#   calendar       the time (flat) or the date and time (centre); the workday track sits under the time
#   calendar.day   flat only: the weekday, to the left of the time
#   calendar.work  the workday fill, a 2 px line drawn over the track (see the geometry note below)
#   calendar.lon   forex session tags, the open ones bright and the closed ones dim; both bright
#   calendar.ny    is the overlap
# Before a meeting the clock only tints: warn colour from PREMEET_MIN (clock.conf), crit at the start.

export PATH="/usr/local/bin:$PATH"
source "$HOME/.config/sketchybar/plugins/hover.sh"

if [ "$SENDER" = "mouse.exited.global" ]; then
  sketchybar --set calendar popup.drawing=off
  exit 0
fi

PIDFILE="${TMPDIR:-/tmp}/sketchybar_clock_tick.pid"
TICKER=alive
PID=; [ -r "$PIDFILE" ] && read -r PID < "$PIDFILE"
# Alive means the pid is a clock ticker, not just any process that reused the number. A duplicate start
# is harmless: the ticker takes an exclusive lock and a second one exits at once (clock_lib.py cmd_tick).
if [ -z "$PID" ] || ! ps -p "$PID" -o command= 2>/dev/null | grep -q "clock_lib.py tick"; then
  TICKER=dead
  nohup python3 "$HOME/.config/sketchybar/plugins/clock_lib.py" tick >/dev/null 2>&1 &
fi
# A routine poll while the ticker lives has nothing to add: the ticker already changed the minute.
[ "$SENDER" = "routine" ] && [ "$TICKER" = alive ] && exit 0

source "$HOME/.config/sketchybar/plugins/style.sh"
source "$HOME/.config/sketchybar/colors.sh"

if [ "$BAR_STYLE" = flat ]; then
  source "$HOME/.config/sketchybar/plugins/flat_config.sh"; flat_colors
  REST=$FLAT_REST; WARN=$FLAT_WARN; CRIT=$FLAT_CRIT; BRIGHT=$FLAT_HOVER; DIM=$FLAT_DIM
else
  REST=$LABEL_COLOR; WARN=$ORANGE; CRIT=$RED; BRIGHT=$LABEL_COLOR; DIM="0x66${LABEL_COLOR:4}"
fi

weekday=; time=; meet_state=none; london_open=0; ny_open=0; work_state=off; work_fraction=0
while IFS='=' read -r k v; do
  case $k in
    weekday) weekday=$v ;;
    time) time=$v ;;
    meet_state) meet_state=$v ;;
    london_open) london_open=$v ;;
    ny_open) ny_open=$v ;;
    work_state) work_state=$v ;;
    work_fraction) work_fraction=$v ;;
  esac
done < <(python3 "$HOME/.config/sketchybar/plugins/clock_lib.py" bar "$BAR_STYLE"; [ -n "$CLOCK_FAKE" ] && printf "%b\n" "$CLOCK_FAKE")   # CLOCK_FAKE: test use only (crops of states), extra key=value lines that win; never set in production

# Before a meeting is amber, at the start red: the themes' own warn slot is too close to red to tell apart
# (starship ff6a3d against ff5f4a). Matte Black's yellow slot is a red, its amber sits in the green slot.
WARN=$YELLOW; [ "$THEME" = matteblack ] && WARN=$GREEN
case $meet_state in pre) tint=$WARN ;; now) tint=$CRIT ;; *) tint=$REST ;; esac
[ "$london_open" = 1 ] && LC=$BRIGHT || LC=$DIM
[ "$ny_open" = 1 ] && NC=$BRIGHT || NC=$DIM

# Geometry. TW is the time's width in px (a fixed label.width, so the line has exact ends). The
# workday line is two layers: the track is calendar's label.background (a full-width 1 px rect), the
# fill is calendar.work, a 2 px item that sits right of the time and is pulled back over it with a
# negative padding_left; its padding_right gives the width back, so it takes no room. Spike result
# (SketchyBar 2.24.1): label.background and item.background ignore padding as an inset, so the fill
# cannot be an inset rect, but negative padding_left does overlap neighbours.
if [ "$BAR_STYLE" = flat ]; then
  TW=39; LINE_Y=-9; TFONT="$TEXT_FONT:SemiBold:13.0"; SFONT="$TEXT_FONT:Bold:11.0"; LON="London"; NY="New York"
else
  TW=44; LINE_Y=-10; TFONT="$TEXT_FONT:Bold:12.0"; SFONT="$TEXT_FONT:Bold:11.0"; LON="London"; NY="NY"
fi
FILL=$(awk -v f="$work_fraction" -v w=$TW 'BEGIN{printf "%d", f*w+0.5}')
[ "$work_state" = off ] && TRACKON=off || TRACKON=on
[ "$FILL" -gt 0 ] && FILLON=on || FILLON=off
[ "$work_state" = off ] && FILLON=off

args=()
if [ "$BAR_STYLE" = flat ]; then
  # Left to right in the q slot: weekday, time, workday fill, London, New York, then the island gap
  args+=(--set calendar.day position=q drawing=on label="$weekday" label.color=$tint
           label.font="$TFONT" label.padding_left=0 label.padding_right=5 padding_left=0 padding_right=0
         --set calendar position=q label="$time" label.color=$tint label.font="$TFONT"
           label.width=$TW label.align=center label.padding_left=0 label.padding_right=0
           padding_left=0 padding_right=0
         --set calendar.work position=q drawing=on label.width=$FILL padding_left=-$TW padding_right=$((TW - FILL))
         --set calendar.lon position=q drawing=on label="$LON" label.color=$LC label.font="$SFONT" padding_left=12
         --set calendar.ny position=q drawing=on label="$NY" label.color=$NC label.font="$SFONT" padding_left=10
           padding_right=${ISLAND_HALF:-65}
         --move calendar.work before calendar --move calendar.lon before calendar.work
         --move calendar.ny before calendar.lon --move calendar.day after calendar)
else
  args+=(--set calendar.day drawing=off
         --set calendar icon="$weekday" label="$time" icon.color=$tint label.color=$tint
           label.width=$TW label.align=right padding_right=0
         --set calendar.work position=right drawing=on label.width=$FILL padding_left=-$TW padding_right=$((TW - FILL))
         --set calendar.lon position=right drawing=on label="$LON" label.color=$LC label.font="$SFONT" padding_left=10
         --set calendar.ny position=right drawing=on label="$NY" label.color=$NC label.font="$SFONT" padding_left=8
           padding_right=4
         --move calendar.work before calendar --move calendar.lon before calendar.work
         --move calendar.ny before calendar.lon --move worldclock before calendar.ny)
fi
args+=(--set calendar label.background.drawing=$TRACKON label.background.height=1 label.background.y_offset=$LINE_Y
         label.background.color="0x44${REST:4}"
       --set calendar.work label.background.drawing=off background.drawing=$FILLON background.height=2
         background.y_offset=$LINE_Y background.color=$BRIGHT background.corner_radius=0)
# Zen (plugins/zen.sh) keeps only the time: the weekday, sessions and workday line stay hidden
if [ -e "${TMPDIR:-/tmp}/sketchybar_zen" ]; then
  args+=(--set calendar.day drawing=off --set calendar.work drawing=off --set calendar.lon drawing=off
         --set calendar.ny drawing=off --set calendar label.background.drawing=off)
fi
sketchybar "${args[@]}"
