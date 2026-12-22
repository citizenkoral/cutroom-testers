#!/usr/bin/env bash
# smoke_test.sh [dir=<skill>/smoke] [--dry-run]
# End-to-end check of a fresh install on a synthetic clip, no footage needed:
#   1. preflight (skillconfig.py --check: tools, Chrome, models, binaries)
#   2. builds <dir>/raw.mp4: 65 s of colour bars with a macOS "say" voice reading a few sentences
#   3. transcribe.sh -> words.json, silence maps, framing report (whisper-cli + the Apple Vision helpers)
#   4. dry-runs the shipped plans/example-clip.json against that clip (it warns about assets it cannot find; that is expected)
#   5. renders <dir>/plans/smoke.json: two takes with a punch-in, pair captions, one word behind the speaker, one overlay chip
#      with its sound (Chrome, person masks, ffmpeg) -> <dir>/out/smoke.mp4 + QA stills. --dry-run stops before the render.
set -euo pipefail
[ -f "$HOME/.cutroom/env.sh" ] && . "$HOME/.cutroom/env.sh"   # the editor's own ffmpeg, whisper and Python first
HERE="$(cd "$(dirname "$0")" && pwd)"; SKILL="$(dirname "$HERE")"
DIR="$SKILL/smoke"; DRY=0
for a in "$@"; do if [ "$a" = "--dry-run" ]; then DRY=1; else DIR="$a"; fi; done
echo "== 1/5 preflight"; python3 -I "$HERE/skillconfig.py" --check || { echo "fix the items above (run the editor's setup again), then re-run" >&2; exit 1; }
[ "$(uname -s)" = "Darwin" ] || { echo "the smoke test uses the macOS 'say' voice; this is not macOS" >&2; exit 1; }
mkdir -p "$DIR/plans" "$DIR/work" "$DIR/out"
echo "== 2/5 synthetic clip -> $DIR/raw.mp4"
if [ ! -s "$DIR/raw.mp4" ]; then
  say -o "$DIR/work/speech.aiff" "This is a smoke test for the short form edit skill. Every word you hear should show up as a caption, one or two at a time. The word smoke sits behind the speaker, and a small chip pops in on the right. If the final line reads clean, the install works."
  ffmpeg -y -v error -f lavfi -i "testsrc2=size=1920x1080:rate=30" -i "$DIR/work/speech.aiff" -filter_complex "[1:a]apad=whole_dur=65[a]" \
    -map 0:v -map "[a]" -t 65 -c:v libx264 -preset veryfast -crf 30 -pix_fmt yuv420p -c:a aac -b:a 128k "$DIR/raw.mp4"
fi
echo "== 3/5 transcribe + framing"; "$HERE/transcribe.sh" "$DIR/raw.mp4" "$DIR/work"
echo "== 4/5 dry run of the shipped example plan (missing assets and unmatched words are expected WARNs)"
cp "$SKILL/plans/example-clip.json" "$DIR/plans/example-clip.json"
python3 "$HERE/assemble.py" "$DIR/plans/example-clip.json" --dry-run | grep -v -E "^ffmpeg " | tail -12
echo "== 5/5 smoke plan"
python3 - "$DIR" <<'PY'
import json, sys, os
d = sys.argv[1]; words = json.load(open(os.path.join(d, "work/words.json")))
if len(words) < 8: sys.exit(f"whisper found only {len(words)} words in the synthetic speech; check the model and whisper.log")
sil = [tuple(map(float, l.split())) for l in open(os.path.join(d, "work/silences-tight.txt")) if l.strip()]
end = round(words[-1]["end"] + 0.5, 2)
# jump cut on the first real pause after a third of the speech, so the second take gets a punch-in
cut = next(((s, e) for s, e in sil if s > words[0]["start"] + 3 and e - s >= 0.3 and s < end - 3), None)
segs = [{"in": max(0.0, words[0]["start"] - 0.2), "out": cut[0], "zoom": 1.0}, {"in": cut[1], "out": end, "zoom": 1.1}] if cut else [{"in": max(0.0, words[0]["start"] - 0.2), "out": end}]
plan = {"source": "../raw.mp4", "words": "../work/words.json", "silences": "../work/silences.txt", "silences_tight": "../work/silences-tight.txt",
        "output": "../out/smoke.mp4", "pad_in": 0.15, "pad_out": 0.08,
        # colour bars have no head, so the framing report's "auto" placement means nothing here: positions are pinned
        "captions": {"enabled": True, "max_words": 2, "max_chars": 16, "highlight": "pair", "lower": True, "upper": False, "margin_v": 620, "engine": "png"},
        "segments": segs,
        "text_behind": [{"word": "SMOKE", "on_word": "smoke", "dur": 2.0, "style": {"y": 0.3, "size": 240}}],
        "overlays": [{"type": "text", "text": "it works", "on_word": "chip", "dur": 2.5, "style": {"x": 0.72, "y": 0.5, "rotate": 4, "size": 64}, "anim": {"in": "pop", "out": "pop"}}]}
json.dump(plan, open(os.path.join(d, "plans/smoke.json"), "w"), indent=1)
print(f"plan: {len(segs)} take(s) {segs}, {len(words)} words, text_behind + overlay chip -> plans/smoke.json")
PY
python3 "$HERE/assemble.py" "$DIR/plans/smoke.json" --dry-run | grep -v -E "^ffmpeg " | tail -8
if [ "$DRY" = 1 ]; then echo "== dry run only: no render requested (drop --dry-run to render $DIR/out/smoke.mp4)"; exit 0; fi
python3 "$HERE/assemble.py" "$DIR/plans/smoke.json" --stills 4 | tail -6
[ -s "$DIR/out/smoke.mp4" ] || { echo "no output file" >&2; exit 1; }
echo; echo "SMOKE TEST PASSED: open $DIR/out/smoke.mp4 and the stills in $DIR/out/qa/smoke/ (captions following the voice, SMOKE behind the bars, an 'it works' chip)."
