#!/bin/bash

calendar=(
  icon=cal
  icon.font="$TEXT_FONT:Black:12.0"
  icon.padding_right=0
  label.font="$TEXT_FONT:Bold:12.0"
  label.width=45
  label.align=right
  padding_left=15
  update_freq=30   # fallback only: the minute is changed by the ticker below, exactly at :00
  script="$PLUGIN_DIR/calendar.sh"
  popup.align=right
  click_script="$PLUGIN_DIR/calendar_click.sh"
)

# Satellites of the clock (plugins/calendar.sh places and fills them every minute): calendar.day the
# flat weekday, calendar.work the workday line's fill, calendar.lon and calendar.ny the forex session
# tags. Plain items with no script of their own; a click on any of them opens the same popup.
sat=(icon.drawing=off label="" label.padding_left=0 label.padding_right=0 padding_left=0 padding_right=0
     click_script="$PLUGIN_DIR/calendar_click.sh")

sketchybar --add event calendar_tick                \
           --add item calendar right                \
           --set calendar "${calendar[@]}"          \
           --subscribe calendar system_woke mouse.exited.global calendar_tick \
           --add item calendar.day right --set calendar.day "${sat[@]}" drawing=off \
           --add item calendar.work right --set calendar.work "${sat[@]}" drawing=off \
           --add item calendar.lon right --set calendar.lon "${sat[@]}" label.font="$TEXT_FONT:Bold:11.0" drawing=off \
           --add item calendar.ny right --set calendar.ny "${sat[@]}" label.font="$TEXT_FONT:Bold:11.0" drawing=off

# The minute ticker: one sleeping process (plugins/clock_lib.py tick) that triggers calendar_tick
# at every :00. Replaced on each load; plugins/calendar.sh restarts it if it ever dies.
pkill -f "clock_lib.py tick" 2>/dev/null
nohup python3 "$PLUGIN_DIR/clock_lib.py" tick >/dev/null 2>&1 &
