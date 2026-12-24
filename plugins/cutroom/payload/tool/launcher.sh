#!/bin/sh
# Cutting Room: the one command behind everything.
#   cutroom setup | check [--full] | open [--no-browser] | stop | status | update [--here] | remove [--yes] | run <command...>
# `run` starts any command with the editor's own Python, Node, ffmpeg and whisper first, e.g.  cutroom run python3 scripts/assemble.py plan.json
ID="cutroom"; TITLE="Cutting Room"
SELF="$0"; case "$SELF" in /*) ;; *) SELF="$PWD/$SELF" ;; esac
PAYLOAD="$(cd "$(dirname "$SELF")/.." && pwd)"
HOME_DIR="${CUTROOM_HOME:-$HOME/.cutroom}"
PY="$HOME_DIR/runtime/python/bin/python3"
cmd="${1:-status}"; [ $# -gt 0 ] && shift
case "$cmd" in
  setup|update)
    # update looks for a newer version first (refresh.py), which comes back here as `update --here` from the newest one
    if [ "$cmd" = update ] && [ "${1:-}" != "--here" ] && [ -f "$HOME_DIR/state.json" ] && "$PY" -I -c "" 2>/dev/null; then
      exec "$PY" -I -B "$PAYLOAD/tool/refresh.py" "$PAYLOAD"
    fi
    if [ "$cmd" = update ] && [ -f "$HOME_DIR/state.json" ]; then echo "Bringing this Mac up to $TITLE 0.4.2 (only what changed is fetched)."; fi
    exec /bin/sh "$PAYLOAD/tool/setup.sh" "$PAYLOAD" "$HOME_DIR" ;;
  remove)
    exec /bin/sh "$PAYLOAD/tool/remove.sh" "$PAYLOAD" "$HOME_DIR" "$@" ;;
  run)
    [ -f "$HOME_DIR/env.sh" ] || { echo "$TITLE is not set up on this Mac yet. Say \"set up the editor\" first."; exit 2; }
    . "$HOME_DIR/env.sh"; [ "${1:-}" = "--" ] && shift
    [ $# -gt 0 ] || { echo "usage: $ID run <command...>"; exit 2; }
    exec "$@" ;;
  version|--version)
    echo "$TITLE 0.4.2" ;;
  *)
    [ -x "$PY" ] && [ -f "$HOME_DIR/state.json" ] || { echo "$TITLE is not set up on this Mac yet. Say \"set up the editor\" first."; exit 2; }
    exec "$PY" -I -B "$PAYLOAD/tool/tool.py" "$cmd" "$@" ;;
esac
