#!/bin/bash
# World clock (items/worldclock.sh). Hover and closing are handled here; everything else is
# plugins/worldclock.py, which gets the theme colours and the bar style through the environment.
#   worldclock.sh                 the bar item's own events (click: open/close, right click: refresh)
#   worldclock.sh toggle <what>   a popup row was clicked: hour24, offset (shift-click: units)
#   worldclock.sh city <n>|add|reset   a city row (option-click removes), Add a city, the shift reset row
#   a mouse.scrolled event on an open popup shifts every clock by 30 minutes; the shift lives in a temp
#   file and is dropped when the popup closes. A routine tick (every 30 s) refreshes the labels while open.
export PATH="/usr/local/bin:$PATH"
source "$HOME/.config/sketchybar/plugins/hover.sh"

if [ "$SENDER" = "mouse.exited.global" ]; then
  rm -f "${TMPDIR:-/tmp}/sketchybar_worldclock_shift"
  sketchybar --set worldclock popup.drawing=off
  exit 0
fi

# the periodic tick only matters while the popup is open
if [ "$SENDER" = "routine" ] || [ "$SENDER" = "forced" ]; then
  [ "$(sketchybar --query worldclock | jq -r '.popup.drawing')" = "on" ] || exit 0
fi

source "$HOME/.config/sketchybar/colors.sh"
source "$HOME/.config/sketchybar/plugins/style.sh"
export WHITE GREY YELLOW GREEN THEME ACCENT POPUP_BACKGROUND_COLOR BAR_STYLE TEXT_FONT SENDER BUTTON MODIFIER
exec /usr/bin/python3 -I "$HOME/.config/sketchybar/plugins/worldclock.py" "$@"
