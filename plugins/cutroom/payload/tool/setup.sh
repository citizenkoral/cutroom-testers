#!/bin/sh
# Cutting Room setup. Plain sh and only the tools every Mac has (curl, tar, shasum): no Homebrew, no developer tools, no password.
#
#   setup.sh <payload> <home>             start the work in the background if it is not running, then show its progress
#   setup.sh <payload> <home> --worker    the background work itself (stage 1 here, then the editor's own Python takes over)
#
# Safe to run again at any time: finished steps are skipped and a half-finished download carries on where it stopped.
# The watcher gives up after CUTROOM_WAIT seconds (default 540) and exits 75; the work keeps going, run it again to keep watching.
set -u
PAYLOAD="${1:?}"; HOME_DIR="${2:?}"; MODE="${3:-watch}"
. "$PAYLOAD/bootstrap.env"
LOGS="$HOME_DIR/logs"; OUT="$LOGS/setup.out"; LOG="$LOGS/setup.log"; STATUS="$HOME_DIR/setup.status"; PIDF="$HOME_DIR/setup.pid"
CACHE="$(eval "printf '%s' \"\${${ENVP}_CACHE_DIR:-}\"")"; [ -n "$CACHE" ] || CACHE="$HOME_DIR/cache"
PY="$HOME_DIR/runtime/python/bin/python3"

alive() { [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF" 2>/dev/null)" 2>/dev/null; }
# the Mac's shasum is a Perl script; should a future macOS drop Perl, openssl (always there) gives the same answer
sha256_of() {
  if [ -x /usr/bin/perl ] && [ -x /usr/bin/shasum ]; then /usr/bin/shasum -a 256 "$1" 2>/dev/null | cut -d' ' -f1
  else /usr/bin/openssl dgst -sha256 "$1" 2>/dev/null | sed 's/.*= *//'; fi
}

# ------------------------------------------------------------------------------------------------ the watcher
if [ "$MODE" != "--worker" ]; then
  mkdir -p "$LOGS" 2>/dev/null || { echo "$TITLE could not make its folder ($HOME_DIR). Check that your home folder can be written to, then run setup again."; exit 1; }
  [ -f "$HOME_DIR/.$ID-home" ] || : > "$HOME_DIR/.$ID-home"
  if alive; then
    echo "Setup is already running. Here is where it is:"
  else
    : > "$OUT"; echo running > "$STATUS"
    # its own session, so it carries on if this window, or Claude, goes away
    if [ -x /usr/bin/perl ]; then
      /usr/bin/perl -e 'use POSIX qw(setsid); setsid(); exec @ARGV' /bin/sh "$0" "$PAYLOAD" "$HOME_DIR" --worker </dev/null >>"$LOG" 2>&1 &
    else
      nohup /bin/sh "$0" "$PAYLOAD" "$HOME_DIR" --worker </dev/null >>"$LOG" 2>&1 &
    fi
    echo $! > "$PIDF"
  fi
  LIMIT="$(eval "printf '%s' \"\${${ENVP}_WAIT:-540}\"")"; n=0; t=0
  while :; do
    total="$(wc -l < "$OUT" 2>/dev/null | tr -d ' ')"; total="${total:-0}"
    if [ "$total" -gt "$n" ]; then sed -n "$((n + 1)),${total}p" "$OUT"; n="$total"; fi
    st="$(cat "$STATUS" 2>/dev/null)"
    case "$st" in
      done) exit 0 ;;
      stopped) exit 1 ;;
    esac
    if ! alive; then
      sleep 1; total="$(wc -l < "$OUT" 2>/dev/null | tr -d ' ')"; [ "${total:-0}" -gt "$n" ] && sed -n "$((n + 1)),${total}p" "$OUT"
      st="$(cat "$STATUS" 2>/dev/null)"; [ "$st" = done ] && exit 0; [ "$st" = stopped ] && exit 1
      # it said why but could not record that it stopped (a full disk does this): its own words are enough
      case "$(tail -2 "$OUT" 2>/dev/null)" in *"Setup stopped"*|*"Nothing is broken"*) exit 1 ;; esac
      echo "Setup stopped before it finished, and did not say why. Nothing is broken: run setup again and it picks up where it stopped."
      echo "(Details are in $LOG)"
      exit 1
    fi
    sleep 1; t=$((t + 1))
    if [ "$t" -ge "$LIMIT" ]; then
      echo "Setup is still working in the background. Run setup again to keep watching; nothing is lost."
      exit 75
    fi
  done
fi

# ------------------------------------------------------------------------------------------------ the worker, stage 1
say() { printf '%s\n' "$*" >> "$OUT"; }
# stop: something the person can sort out, after which running setup again carries on. halt: this Mac cannot run it at all.
stop() { say "Setup stopped: $*"; say "Nothing is broken. When that is sorted, run setup again: it picks up where it stopped."; echo stopped > "$STATUS"; rm -f "$PIDF"; exit 1; }
halt() { say "$*"; echo stopped > "$STATUS"; rm -f "$PIDF"; exit 1; }
echo "---- setup worker started $(date '+%Y-%m-%d %H:%M:%S') ----"

[ "$(uname -s)" = "Darwin" ] || halt "$TITLE only runs on a Mac."
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != "1" ]; then
  halt "$TITLE needs a Mac with Apple silicon (M1 or newer). This Mac has an Intel chip, so it cannot run it."
fi
osv="$(sw_vers -productVersion 2>/dev/null)"; osmaj="${osv%%.*}"; osrest="${osv#*.}"; osmin="${osrest%%.*}"; [ "$osrest" = "$osv" ] && osmin=0
needmaj="${MIN_MACOS%%.*}"; needmin="${MIN_MACOS#*.}"; needmin="${needmin%%.*}"
if [ "${osmaj:-0}" -lt "$needmaj" ] || { [ "${osmaj:-0}" -eq "$needmaj" ] && [ "${osmin:-0}" -lt "$needmin" ]; }; then
  halt "$TITLE needs macOS $MIN_MACOS or newer. This Mac has macOS $osv. Update macOS in System Settings, then run setup again."
fi

mkdir -p "$HOME_DIR/runtime" "$HOME_DIR/bin" "$CACHE" 2>/dev/null || stop "$TITLE could not write to $HOME_DIR. Check that your home folder can be written to."

say "Setting up $TITLE on this Mac. One time only; no password needed."

if [ ! -x "$PY" ] || [ "$(cat "$HOME_DIR/runtime/python.pin" 2>/dev/null)" != "$PY_SHA256" ]; then
  if [ ! -f "$HOME_DIR/state.json" ]; then
    say "It will download about $DOWNLOAD_MB MB (about $DOWNLOAD_MB_CHROME MB if this Mac has no Google Chrome)."
    say "That usually takes $USUAL_TIME on a home connection. You can keep using the Mac."
  fi
  free_mb="$(df -m "$HOME_DIR" 2>/dev/null | awk 'NR==2 {print $4}')"
  skip_space="$(eval "printf '%s' \"\${${ENVP}_TEST_SKIP_SPACE_CHECK:-}\"")"
  if [ -z "$skip_space" ] && [ -n "$free_mb" ] && [ "$free_mb" -lt "$NEED_MB" ]; then
    # (no quotes inside $( ) inside quotes here: the Mac's own sh is an old bash that misreads them)
    need_gb="$(awk -v m="$NEED_MB" 'BEGIN { printf "%.1f", m / 1024 }' </dev/null)"
    if [ "$free_mb" -ge 1024 ]; then free_txt="$(awk -v m="$free_mb" 'BEGIN { printf "%.1f GB", m / 1024 }' </dev/null)"; else free_txt="$free_mb MB"; fi
    stop "There is not enough free space. Setup needs about $need_gb GB and this Mac has $free_txt free. Free up some space (emptying the Trash is a good start)."
  fi
  say "Step 1 of $STEPS: $PY_TITLE ($PY_MB MB)"
  part="$CACHE/$PY_FILE"
  have=""; [ -f "$part" ] && [ "$(sha256_of "$part")" = "$PY_SHA256" ] && have=1
  if [ -z "$have" ]; then
    rc=0
    curl -fL -A "$UA" --retry 2 --retry-delay 2 --connect-timeout 20 --speed-limit 2000 --speed-time 60 -C - -o "$part.part" "$PY_URL" 2>>"$LOG" || rc=$?
    if [ "$rc" = 33 ] || [ "$rc" = 36 ]; then rm -f "$part.part"; rc=0; curl -fL -A "$UA" --retry 2 --connect-timeout 20 -o "$part.part" "$PY_URL" 2>>"$LOG" || rc=$?; fi
    # newer curl reports a missing file as 56, older as 22: go by what it said
    if [ "$rc" != 0 ] && tail -2 "$LOG" | grep -q "returned error: 4"; then rc=22; fi
    if [ "$rc" != 0 ] && tail -2 "$LOG" | grep -q "returned error: 5"; then stop "The download server is having trouble right now (Python). Try again in a little while."; fi
    case "$rc" in
      0) ;;
      5|6|7) stop "This Mac does not seem to be online, or something is blocking downloads. Connect to the internet." ;;
      23) stop "The Mac ran out of space while downloading. Free up some space (emptying the Trash is a good start)." ;;
      28) stop "The download stalled. The connection may be too slow or dropping out right now." ;;
      22) halt "Setup stopped: One download address no longer works (Python). This copy of $TITLE needs updating; setup cannot finish until then." ;;
      35|51|58|59|60|77|83|90|91) stop "A secure connection could not be made. Check that the Mac's date and time are right; a work or school network may also be blocking downloads." ;;
      *) stop "A download failed (Python, curl code $rc). Check the internet connection." ;;
    esac
    got="$(sha256_of "$part.part")"
    if [ "$got" != "$PY_SHA256" ]; then rm -f "$part.part"; stop "A download did not arrive intact (Python). That is usually a hiccup in the connection."; fi
    mv "$part.part" "$part"
  fi
  rm -rf "$HOME_DIR/runtime/python.new" "$HOME_DIR/runtime/python.old"
  mkdir -p "$HOME_DIR/runtime/python.new" || stop "$TITLE could not write to $HOME_DIR."
  if ! tar -xzf "$part" -C "$HOME_DIR/runtime/python.new" --strip-components=1 2>>"$LOG"; then
    rm -rf "$HOME_DIR/runtime/python.new"
    free_mb="$(df -m "$HOME_DIR" 2>/dev/null | awk 'NR==2 {print $4}')"
    if [ -n "$free_mb" ] && [ "$free_mb" -lt 200 ]; then stop "The Mac ran out of space while unpacking. Free up some space (emptying the Trash is a good start)."; fi
    rm -f "$part"; stop "Python could not be unpacked."
  fi
  [ -d "$HOME_DIR/runtime/python" ] && mv "$HOME_DIR/runtime/python" "$HOME_DIR/runtime/python.old"
  mv "$HOME_DIR/runtime/python.new" "$HOME_DIR/runtime/python"; rm -rf "$HOME_DIR/runtime/python.old"
  if ! "$PY" -I -c "import ssl, json, hashlib, plistlib" 2>>"$LOG"; then stop "Python was unpacked but does not start on this Mac."; fi
  echo "$PY_SHA256" > "$HOME_DIR/runtime/python.pin"; : > "$HOME_DIR/runtime/python.fresh"
  keep="$(eval "printf '%s' \"\${${ENVP}_CACHE_DIR:-}\"")"; [ -n "$keep" ] || rm -f "$part"
  say "        done"
fi

# ------------------------------------------------------------------------------------------------ stage 2
exec "$PY" -I -B "$PAYLOAD/tool/tool.py" setup-worker
