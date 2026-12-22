#!/bin/sh
# Cutting Room: runs when a Claude session starts. Quick, quiet, and changes nothing outside this session.
# It adds ONE line to the session: "if the editor's session.sh is there, read it". That file (written by setup, deleted by
# remove) lets Claude find the editor's tools without changing which python3, node or ffmpeg a person's own work gets:
#   - a tool this Mac does not have is lent from the editor's folder;
#   - a tool this Mac has stays in charge, except for commands that touch the editor's folder or the Edits folder.
# Once the editor is removed the line does nothing. A file named no-session-path in the editor's folder switches it off.
HOME_DIR="${CUTROOM_HOME:-$HOME/.cutroom}"
ROOT="$(cd "$(dirname "$0")/.." 2>/dev/null && pwd)"
if [ ! -f "$HOME_DIR/state.json" ] || [ ! -f "$HOME_DIR/session.sh" ]; then
  echo "The Cutting Room video-editor plugin is on but not set up on this Mac yet. If the person wants to edit a video, run /cutroom:setup first (one time)."
  exit 0
fi
want="$(sed -n 's/.*"payload_sha": *"\([0-9a-f]\{8\}\).*/\1/p' "$ROOT/payload/manifest.json" 2>/dev/null | head -1)"
have="$(readlink "$HOME_DIR/app/current" 2>/dev/null)"
case "$have" in *"-$want") ;; *) [ -n "$want" ] && echo "Cutting Room was updated in Claude. Before editing, run /cutroom:update once so this Mac's copy matches." ;; esac
[ -n "${CLAUDE_ENV_FILE:-}" ] || exit 0
printf '[ -f "%s/session.sh" ] && . "%s/session.sh"\n' "$HOME_DIR" "$HOME_DIR" >> "$CLAUDE_ENV_FILE"
exit 0
