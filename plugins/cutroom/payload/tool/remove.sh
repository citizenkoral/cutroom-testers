#!/bin/sh
# Cutting Room remove. Plain sh on purpose, so it still works when the rest is broken.
#   remove.sh <payload> <home>          says what would be removed, removes nothing
#   remove.sh <payload> <home> --yes    removes it
# Removes: the page's background item, the private folder, and the "Open the editor" link in the Edits folder.
# Never touches the person's videos or edits.
set -u
PAYLOAD="${1:?}"; HOME_DIR="${2:?}"; GO="${3:-}"
. "$PAYLOAD/bootstrap.env"
MARK="$HOME_DIR/.$ID-home"

# refuse anything that is not plainly this editor's own folder
case "$HOME_DIR" in /*) ;; *) echo "Remove stopped: the folder is not a full path ($HOME_DIR)."; exit 1 ;; esac
depth="$(printf '%s' "$HOME_DIR" | tr -cd '/' | wc -c | tr -d ' ')"
if [ "$HOME_DIR" = "$HOME" ] || [ "$depth" -lt 3 ]; then echo "Remove stopped: $HOME_DIR does not look like the editor's own folder."; exit 1; fi

LABEL="$AGENT_LABEL"; PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
if [ -f "$HOME_DIR/agent.txt" ]; then
  l="$(sed -n 1p "$HOME_DIR/agent.txt")"; p="$(sed -n 2p "$HOME_DIR/agent.txt")"
  [ -n "$l" ] && LABEL="$l"; [ -n "$p" ] && PLIST="$p"
fi

if [ ! -f "$MARK" ]; then
  if [ -f "$PLIST" ]; then
    [ "$GO" = "--yes" ] || { echo "$TITLE's folder is already gone. One leftover remains: its background item. Run remove again with --yes to clear it."; exit 3; }
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null; rm -f "$PLIST"; echo "Cleared $TITLE's leftover background item."
    exit 0
  fi
  echo "Nothing to remove: $TITLE is not set up on this Mac."; exit 0
fi

size="$(du -sh "$HOME_DIR" 2>/dev/null | cut -f1 | tr -d ' ')"
edits="$(cat "$HOME_DIR/edits-home.txt" 2>/dev/null)"; [ -n "$edits" ] || edits="$HOME/Movies/Edits"
if [ "$GO" != "--yes" ]; then
  echo "This would remove $TITLE from this Mac:"
  echo "  - its own folder, $HOME_DIR (${size:-about 1.5 GB}): the tools, the speech model and your settings"
  echo "  - the page that runs in the background"
  echo "It would NOT touch your videos, edits, Library or graphics in $edits."
  echo "To go ahead, run remove again with --yes."
  exit 3
fi

# anything the person changed in the editor's own files is copied to their My Graphics folder first
PYBIN="$HOME_DIR/runtime/python/bin/python3"
if [ -x "$PYBIN" ]; then
  "$PYBIN" -I -B "$PAYLOAD/tool/tool.py" keep
  if [ $? -eq 4 ]; then echo "Remove stopped: some of the editor's files were changed on this Mac and could not be saved in your Edits folder. Nothing was removed. Check that the folder can be written to, then run remove again."; exit 1; fi
fi

if alive_pid="$(cat "$HOME_DIR/setup.pid" 2>/dev/null)" && [ -n "$alive_pid" ] && kill -0 "$alive_pid" 2>/dev/null; then kill "$alive_pid" 2>/dev/null; fi
# the background item: by name, then by its file, then the old way; and the page's own process, whatever started it
U="gui/$(id -u)"
launchctl bootout "$U/$LABEL" 2>/dev/null
launchctl print "$U/$LABEL" >/dev/null 2>&1 && launchctl bootout "$U" "$PLIST" 2>/dev/null
launchctl print "$U/$LABEL" >/dev/null 2>&1 && launchctl remove "$LABEL" 2>/dev/null
if p="$(cat "$HOME_DIR/page.pid" 2>/dev/null)" && [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then kill "$p" 2>/dev/null; fi
rm -f "$PLIST"
# files made outside the private folder (one path per line); only our own link file is ever listed there
if [ -f "$HOME_DIR/outside-files.txt" ]; then
  while IFS= read -r f; do
    case "$f" in *.webloc) [ -f "$f" ] && grep -q "127.0.0.1" "$f" 2>/dev/null && rm -f "$f" ;; esac
  done < "$HOME_DIR/outside-files.txt"
fi
rm -rf "$HOME_DIR"
if [ -e "$HOME_DIR" ]; then echo "Most of $TITLE was removed, but $HOME_DIR could not be deleted completely. You can drag it to the Trash."; exit 1; fi
echo "$TITLE was removed from this Mac (${size:-its folder} freed)."
echo "Your videos, edits, Library and graphics in $edits were not touched."
echo "If you kept the editor in your Dock, take that icon out: hold Control and click it, then Options, Remove from Dock. The saved app itself is in the Applications folder in your home folder, and can go in the Trash."
echo "Last step, if you want it gone from Claude too: remove the plugin in Claude's Plugins screen."
