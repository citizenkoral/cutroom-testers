#!/usr/bin/env bash
# broll.sh "<prompt>" out.mp4 [duration=5] [model=seedance_2_0]
# Vertical, muted B-roll via the Higgsfield CLI (already authed on this Mac). Prints the credit estimate first.
set -euo pipefail
[ -f "$HOME/.cutroom/env.sh" ] && . "$HOME/.cutroom/env.sh"   # the editor's own tools first
PROMPT="${1:?prompt}"; OUT="${2:?out.mp4}"; DUR="${3:-5}"; MODEL="${4:-seedance_2_0}"
echo "== cost estimate ($MODEL, ${DUR}s, 9:16, 720p, no audio)"
higgsfield generate cost "$MODEL" --prompt "$PROMPT" --aspect_ratio 9:16 --duration "$DUR" --generate_audio false --resolution 720p || true
echo "== generating"
RES=$(higgsfield generate create "$MODEL" --prompt "$PROMPT" --aspect_ratio 9:16 --duration "$DUR" --generate_audio false --resolution 720p --wait --wait-timeout 15m --json)
URL=$(printf '%s' "$RES" | grep -oE 'https://[^"[:space:]]+\.mp4[^"[:space:]]*' | head -1)
[ -n "$URL" ] || { printf '%s\n' "$RES"; echo "no .mp4 URL in the response" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")"; curl -sL -o "$OUT" "$URL"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUT" | xargs -I{} echo "saved $OUT ({}s)"
