#!/bin/bash
# Click the clock: left shows today's and tomorrow's events, right (or shift) toggles zen mode.
export PATH="/usr/local/bin:$PATH"

if [ "$BUTTON" = "right" ] || [ "$MODIFIER" = "shift" ]; then
  exec "$HOME/.config/sketchybar/plugins/zen.sh"
fi

source "$HOME/.config/sketchybar/colors.sh"
source "$HOME/.config/sketchybar/icons.sh"
FONT="SF Pro"
source "$HOME/.config/sketchybar/plugins/style.sh"   # TEXT_FONT: Nunito, or Maple Mono NF in the flat style

if [ "$(sketchybar --query calendar | jq -r '.popup.drawing')" = "on" ]; then
  sketchybar --set calendar popup.drawing=off
  exit 0
fi

# The helper is a tiny app so it has its own Calendars permission; "open" runs it and
# collects its output. Each line is "time<TAB>title".
OUT="${TMPDIR:-/tmp}/sketchybar_cal"
: > "$OUT"
# "open -W" prints "Unable to block on application" when the helper exits before open can wait
# on it. That is harmless, but its exit code is not reliable, so ignore both and wait for the
# helper to finish writing.
source "$HOME/.config/sketchybar/plugins/timeout_lib.sh"
sb_timeout 10 open -g -W --stdout "$OUT" "$HOME/.config/sketchybar/helper/SketchyBarCal.app" --args 2 2>/dev/null
sleep 0.1
for _ in $(seq 40); do pgrep -qx cal || break; sleep 0.1; done

# The popup, direction C "Desk": the day as a hero (big number left, weekday right), the month as
# text rows with the current week tinted and today bracketed, the session and workday lines, then
# the events under Today and Tomorrow headings. All text from clock_lib.py; a monospace font keeps
# the grid columns aligned in every style. Colours: ACCENT for the day and today, GREY for quiet text.
if [ "$BAR_STYLE" = flat ]; then
  source "$HOME/.config/sketchybar/plugins/flat_config.sh"; flat_colors
  TXT=$FLAT_HOVER; QUIET=$FLAT_DIM; TINT="0x1f${WHITE:4}"; RAD=$FLAT_POPUP_RADIUS
else
  TXT=$WHITE; QUIET=$GREY; TINT="0x1f${WHITE:4}"; RAD=4
fi
GW=224   # grid width in px: 7 columns of 4 characters in Maple Mono 12
MONO="Maple Mono NF"
ROW=(icon.width=0 icon.padding_left=0 icon.padding_right=0 label.font="$MONO:Regular:12.0" label.color=$TXT
     label.align=left label.padding_left=0 label.padding_right=0 padding_left=14 padding_right=14
     background.drawing=off background.corner_radius=$RAD)
args=(--remove '/calendar\.event\..*/' --remove '/calendar\.grid\..*/' --remove '/calendar\.info\..*/' --remove '/calendar\.head\..*/')

day=; dayname=; subtitle=; session=; work=
while IFS='=' read -r k v; do
  case $k in day) day=$v ;; dayname) dayname=$v ;; subtitle) subtitle=$v ;; session) session=$v ;; work) work=$v ;; esac
done < <(python3 "$HOME/.config/sketchybar/plugins/clock_lib.py" bar "$BAR_STYLE")
TODAY3=${dayname:0:3}

# Hero: the day number in the accent colour, the weekday right-aligned on the same row
args+=(--add item calendar.grid.hero popup.calendar
       --set calendar.grid.hero "${ROW[@]}" icon="$day" icon.width=60 icon.font="$MONO:Bold:30.0" icon.color=$ACCENT
         icon.padding_left=0 icon.padding_right=0 label="$dayname" label.font="$MONO:Bold:13.0"
         label.width=$((GW - 60)) label.align=right
       --add item calendar.grid.sub popup.calendar
       --set calendar.grid.sub "${ROW[@]}" label="$subtitle" label.font="$MONO:Regular:11.0" label.color=$QUIET label.width=$GW)
G=0
{
  IFS= read -r title; IFS= read -r header
  args+=(--add item calendar.grid.h popup.calendar --set calendar.grid.h "${ROW[@]}" label="$header" label.color=$QUIET label.width=$GW)
  while IFS= read -r wk; do
    G=$((G+1))
    case $wk in
      *\[*) args+=(--add item calendar.grid.$G popup.calendar --set calendar.grid.$G "${ROW[@]}" label="$wk" label.width=$GW
                     label.font="$MONO:Bold:12.0" label.color=$ACCENT background.drawing=on background.color=$TINT
                     background.height=20) ;;
      *)    args+=(--add item calendar.grid.$G popup.calendar --set calendar.grid.$G "${ROW[@]}" label="$wk" label.width=$GW) ;;
    esac
  done
} < <(python3 "$HOME/.config/sketchybar/plugins/clock_lib.py" grid)
args+=(--add item calendar.info.0 popup.calendar --set calendar.info.0 "${ROW[@]}" label="$session" label.font="$MONO:Regular:11.0" label.color=$QUIET
       --add item calendar.info.1 popup.calendar --set calendar.info.1 "${ROW[@]}" label="$work" label.font="$MONO:Regular:11.0" label.color=$QUIET)

# Events: "Mon 14:00<TAB>title"; a heading each time the day changes (Today, then Tomorrow)
row=(icon.font="$MONO:Bold:12.0" icon.width=64 icon.color=$ACCENT
     label.font="$TEXT_FONT:SemiBold:13.0" label.max_chars=40
     padding_left=14 padding_right=14 background.corner_radius=$RAD)
head=(icon.width=0 icon.padding_left=0 icon.padding_right=0 label.font="$TEXT_FONT:Bold:11.0" label.color=$QUIET
      padding_left=14 padding_right=14)
N=0; H=0; LAST=
while IFS=$'\t' read -r when title; do
  [ -z "$when" ] && continue
  if [ "$when" = "DENIED" ]; then
    args+=(--add item calendar.event.0 popup.calendar --set calendar.event.0 "${row[@]}" icon=$CALENDAR label="No access to Calendars")
    N=1; break
  fi
  d=${when%% *}; t=${when#* }
  if [ "$d" != "$LAST" ]; then
    LAST=$d; [ "$d" = "$TODAY3" ] && name=Today || name=Tomorrow
    args+=(--add item calendar.head.$H popup.calendar --set calendar.head.$H "${head[@]}" label="$name"); H=$((H+1))
  fi
  args+=(--add item calendar.event.$N popup.calendar --set calendar.event.$N "${row[@]}" icon="$t" label="$title"
         click_script="open -a Calendar; sketchybar --set calendar popup.drawing=off")
  N=$((N+1)); [ $N -ge 10 ] && break
done < "$OUT"

if [ $N -eq 0 ]; then
  args+=(--add item calendar.event.0 popup.calendar --set calendar.event.0 "${row[@]}" icon=$CALENDAR icon.width=28 label="Nothing today or tomorrow")
fi

sketchybar "${args[@]}" --set calendar popup.drawing=on
