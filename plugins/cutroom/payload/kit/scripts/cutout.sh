#!/bin/bash
# cutout.sh <photo.jpg|png> <out.png> [feather]   -> the person in the photo as a transparent PNG, tightly cropped (Apple Vision, no credits)
# For "pop the person on screen" b-roll (a press headshot works best: one person, plain background). feather = edge blur sigma, default 1.2.
set -euo pipefail
[ -f "$HOME/.cutroom/env.sh" ] && . "$HOME/.cutroom/env.sh"   # the editor's own tools first
in="$1"; out="$2"; feather="${3:-1.2}"; S="$(cd "$(dirname "$0")" && pwd)"; tmp="$(mktemp -d)"
[ -x "$S/person_mask" ] || { echo "cutout.sh: scripts/person_mask missing: run scripts/build_vision.sh" >&2; exit 1; }
"$S/person_mask" "$in" "$tmp" >/dev/null
mask="$tmp/$(basename "${in%.*}").png"
ffmpeg -y -v error -i "$in" -i "$mask" -filter_complex "[1]format=gray,lutyuv=y='if(gt(val,128),255,0)',gblur=sigma=$feather[m];[0][m]alphamerge,format=rgba" "$tmp/raw.png"
# tight crop around the opaque pixels (alpha channel as a grey image -> cropdetect)
crop=$(ffmpeg -v info -loop 1 -t 0.3 -i "$tmp/raw.png" -vf "alphaextract,cropdetect=limit=8:round=2:reset=0" -f null - 2>&1 | grep -o "crop=[0-9:]*" | tail -1 || true)
ffmpeg -y -v error -i "$tmp/raw.png" -vf "${crop:-null}" "$out"
echo "$out $(ffprobe -v error -show_entries stream=width,height -of csv=p=0 "$out" | tr ',' 'x') (${crop:-no crop})"
rm -rf "$tmp"
