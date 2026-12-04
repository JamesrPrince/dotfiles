#!/bin/bash
# sb_timeout <seconds> <command> [args...]: runs the command and kills it when it takes longer.
# macOS has no `timeout`, and a plugin that waits on a slow helper (a CoreWLAN query under heavy load, a
# calendar helper, `gh` on a dead network) piles up behind its own timer: another copy starts every
# update_freq seconds while the last one still waits. Stdout and stderr pass through; the exit code is
# the command's, or 124 when it was killed.
# Usage: out=$(sb_timeout 4 "$HOME/.config/sketchybar/helper/wifi") || out=""
sb_timeout() {
  local secs=$1 pid wd rc
  shift
  "$@" &
  pid=$!
  ( sleep "$secs"; kill "$pid" 2>/dev/null ) >/dev/null 2>&1 &
  wd=$!
  wait "$pid" 2>/dev/null; rc=$?
  pkill -P "$wd" 2>/dev/null; kill "$wd" 2>/dev/null; wait "$wd" 2>/dev/null
  [ "$rc" -eq 143 ] && rc=124
  return "$rc"
}
