#!/bin/bash
# System health: a state dot and the count of things that need a look. Hover for a popup of the reds
# (why, as of); click a row to acknowledge it; click the dot to open the health note.
# Reads ~/.local/share/icor/health.json only (a local file written every 15 minutes by a launchd job).
# Nothing about the source is kept here. Set ICOR_HEALTH_DIR to read it elsewhere.

health=(
  icon=$'●'
  icon.font="Maple Mono NF:Bold:12.0"
  icon.color=$GREY
  label.font="$TEXT_FONT:Bold:12.0"
  label.color=$GREY
  label.padding_right=6
  icon.padding_left=6
  icon.padding_right=2
  padding_left=4
  padding_right=4
  update_freq=60
  updates=on
  popup.align=right
  popup.height=28
  script="$PLUGIN_DIR/health.sh"
)

sketchybar --add item health right \
           --set health "${health[@]}" \
           --subscribe health system_woke mouse.clicked mouse.entered mouse.exited.global
