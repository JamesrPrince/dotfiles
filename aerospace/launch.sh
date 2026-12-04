#!/bin/bash
# Launch-mode actions for AeroSpace (`mode launch` in aerospace.toml; Caps Lock is F18 via launchd/).
#   launch.sh <name>   open or focus an app, or run a tool in a new Ghostty window
#   launch.sh list     "<name>|<description>" per action (the shortcut sheet, keys.py, reads this)
# Tools open in a new Ghostty window through Ghostty's own AppleScript. The first use asks once:
# "AeroSpace wants to control Ghostty" (System Settings > Privacy > Automation).
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh" || exit 0

# Keys run under exec-and-forget, so a failure has nowhere to print: notify instead.
open_app() { /usr/bin/open -b "$1" >/dev/null 2>&1 || ae_notify "could not open $1 (is it installed?)" "Launch"; }

default_browser() { # bundle id of the default https handler, else Safari
  /usr/bin/python3 - <<'PY'
import os, plistlib
try:
    p = plistlib.load(open(os.path.expanduser("~/Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"), "rb"))
    for h in p.get("LSHandlers", []):
        if h.get("LSHandlerURLScheme") == "https" and h.get("LSHandlerRoleAll"):
            print(h["LSHandlerRoleAll"]); raise SystemExit
except Exception:
    pass
print("com.apple.Safari")
PY
}

# claude-console.sh runs its own Ghostty process (pinned title). Ghostty's AppleScript can answer
# from either process, so while that one is up a new window opens in a fresh instance instead:
# otherwise it would inherit the pinned title, float, and quit with the console.
console_running() { /usr/bin/pgrep -f 'ghostty.*--title=claude-console' >/dev/null 2>&1; }

ghostty_window() { # ghostty_window [command]  (no command: a plain shell)
  if console_running; then
    if [ -n "$1" ]; then set -- -e "$1"; else set --; fi
    /usr/bin/open -na Ghostty --args --keybind=global:ctrl+grave_accent=unbind "$@" >/dev/null 2>&1 \
      || ae_notify "could not open a Ghostty window" "Launch"
    return
  fi
  /usr/bin/osascript - "$1" <<'AS' >/dev/null 2>&1 || ae_notify "could not open a Ghostty window (Automation permission?)" "Launch"
on run argv
  tell application "Ghostty"
    if (item 1 of argv) is "" then
      new window
    else
      set cfg to new surface configuration
      set command of cfg to (item 1 of argv)
      new window with configuration cfg
    end if
    activate
  end tell
end run
AS
}

case "${1:-}" in
  browser) open_app "$(default_browser)" ;;
  ghostty) open_app com.mitchellh.ghostty ;;
  new)     ghostty_window "" ;;
  finder) open_app com.apple.finder ;;
  code) open_app com.microsoft.VSCodeInsiders ;;
  cosima) open_app app.cosima.mac ;;
  btop)    ghostty_window "/usr/local/bin/btop" ;;
  lazygit) ghostty_window "/usr/local/bin/lazygit" ;;
  lazydocker) ghostty_window "/usr/local/bin/lazydocker" ;;
  yazi)    ghostty_window "/usr/local/bin/yazi" ;;
  slack) open_app com.tinyspeck.slackmacgap ;;
  whatsapp) open_app net.whatsapp.WhatsApp ;;
  notion) open_app notion.id ;;
  claude) open_app com.anthropic.claudefordesktop ;;
  outlook) open_app com.microsoft.Outlook ;;
  excel) open_app com.microsoft.Excel ;;
  spotify) open_app com.spotify.client ;;
  list)
    cat <<'LIST'
browser|Browser
ghostty|Ghostty
new|New Ghostty window
finder|Finder
code|VS Code
cosima|Cosima
btop|btop
lazygit|lazygit
lazydocker|lazydocker
yazi|yazi
slack|Slack
whatsapp|WhatsApp
notion|Notion
claude|Claude
outlook|Outlook
excel|Excel
spotify|Spotify
LIST
    ;;
  *) echo "usage: launch.sh <name> | list" >&2; exit 2 ;;
esac
