#!/usr/bin/env bash
# transcribe.sh <video-or-audio> [workdir=work] [model.bin]
# Produces: workdir/audio.wav, words.json ([{w,start,end}]), transcript.txt, transcript.timed.txt
# Needs: ffmpeg, whisper-cli (brew install whisper-cpp), a ggml model in the config.json whisper_model_dir (default ~/.whisper).
# Model choice: arg 3, else $WHISPER_MODEL, else config.json "whisper_model", else small/medium/base .en in whisper_model_dir.
set -euo pipefail
[ -f "$HOME/.cutroom/env.sh" ] && . "$HOME/.cutroom/env.sh"   # the editor's own ffmpeg, whisper and Python first
IN="${1:?usage: transcribe.sh <media> [workdir] [model]}"; OUT="${2:-work}"
HERE="$(cd "$(dirname "$0")" && pwd)"
MODEL_DIR="$(python3 -I "$HERE/skillconfig.py" whisper_model_dir)"
MODEL="${3:-${WHISPER_MODEL:-$(python3 -I "$HERE/skillconfig.py" whisper_model)}}"
mkdir -p "$OUT"
if [ -z "$MODEL" ]; then
  for c in "$MODEL_DIR/ggml-small.en.bin" "$MODEL_DIR/ggml-medium.en.bin" "$MODEL_DIR/ggml-base.en.bin"; do
    [ -f "$c" ] && MODEL="$c" && break
  done
fi
if [ ! -f "${MODEL:-/nonexistent}" ]; then
  echo "No whisper model in $MODEL_DIR (config.json whisper_model_dir). Download one (small.en is the sweet spot for talking heads):" >&2
  echo "  mkdir -p \"$MODEL_DIR\" && curl -L -o \"$MODEL_DIR/ggml-small.en.bin\" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en.bin" >&2
  exit 1
fi
command -v whisper-cli >/dev/null || { echo "whisper-cli missing: run the editor's setup again" >&2; exit 1; }
echo "model: $MODEL"
# -ml 1 -sow => one word per segment => word-level timestamps in the JSON
# VAD (Silero) anchors word times to real speech; without it whisper drifts into dead gaps between takes.
VAD=(); [ -f "$MODEL_DIR/ggml-silero-v5.1.2.bin" ] && VAD=(--vad -vm "$MODEL_DIR/ggml-silero-v5.1.2.bin" -vt 0.5 -vsd 300 -vp 60) \
  || echo "no VAD model (optional, recommended): curl -L -o \"$MODEL_DIR/ggml-silero-v5.1.2.bin\" https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin" >&2
# The same recording, model and settings give the same transcript, so it is made once (Dec 17 2026). Before, every call
# listened to the whole recording again, and wrote over words.json, which threw away any word a person or an editing run
# had corrected by hand. The key is the recording's size and a checksum of its first and last 4 MB (so a copy or a move
# still counts as the same recording), the model file, the VAD settings and this script's version. TRANSCRIBE_FRESH=1 forces a new one.
KEY="$(python3 -I - "$IN" "$MODEL" "${VAD[*]:-novad}" <<'PY'
import hashlib, os, sys
def ident(p):
    n = os.path.getsize(p); h = hashlib.sha1(str(n).encode())
    with open(p, "rb") as f:
        h.update(f.read(4 << 20))
        if n > (8 << 20): f.seek(n - (4 << 20)); h.update(f.read(4 << 20))
    return h.hexdigest()[:20]
print("t2", ident(sys.argv[1]), os.path.basename(sys.argv[2]), os.path.getsize(sys.argv[2]), hashlib.sha1(sys.argv[3].encode()).hexdigest()[:8])
PY
)"
if [ "${TRANSCRIBE_FRESH:-}" != 1 ] && [ -f "$OUT/.transcribe.key" ] && [ "$(cat "$OUT/.transcribe.key")" = "$KEY" ] \
   && [ -s "$OUT/words.json" ] && [ -s "$OUT/transcript.txt" ] && [ -s "$OUT/transcript.timed.txt" ] && [ -s "$OUT/audio.wav" ] && [ -f "$OUT/silences.txt" ] && [ -f "$OUT/silences-tight.txt" ]; then
  echo "transcript: reused (the same recording, model and settings were transcribed here before; TRANSCRIBE_FRESH=1 to do it again)"
  echo "wrote $OUT/words.json $OUT/transcript.txt $OUT/transcript.timed.txt"
  exit 0
fi
rm -f "$OUT/.transcribe.key"
ffmpeg -y -v error -i "$IN" -vn -ac 1 -ar 16000 -c:a pcm_s16le "$OUT/audio.wav"
whisper-cli -m "$MODEL" -f "$OUT/audio.wav" -l en -t "$(sysctl -n hw.ncpu 2>/dev/null || echo 4)" "${VAD[@]}" -ml 1 -sow -oj -of "$OUT/whisper" >"$OUT/whisper.log" 2>&1
python3 -I "$HERE/normalize_words.py" "$OUT/whisper.json" "$OUT"
echo "wrote $OUT/words.json $OUT/transcript.txt $OUT/transcript.timed.txt"
# { grep || true; }: grep exits 1 when it matches nothing, and with pipefail that ended the script on footage with no pause in it.
# No silence is a fair answer: the file is written empty and everything after it still runs.
ffmpeg -hide_banner -i "$OUT/audio.wav" -af silencedetect=noise=-45dB:d=0.25 -f null - 2>&1 | { grep -oE "silence_(start|end): [0-9.]+" || true; } | paste - - | awk '{print $2, $4}' > "$OUT/silences.txt"
echo "wrote $OUT/silences.txt ($(wc -l < "$OUT/silences.txt" | tr -d ' ') silences; assemble.py snaps cuts to these)"
ffmpeg -hide_banner -i "$OUT/audio.wav" -af silencedetect=noise=-35dB:d=0.2 -f null - 2>&1 | { grep -oE "silence_(start|end): [0-9.]+" || true; } | paste - - | awk '{print $2, $4}' > "$OUT/silences-tight.txt"
echo "wrote $OUT/silences-tight.txt (louder threshold; assemble.py uses it for segment ENDS so breath/movement after a word is not kept)"
python3 -I "$HERE/pause_words.py" "$OUT/words.json" "$OUT/silences.txt" | head -1   # words whisper parked inside a pause move to its edge (full list: run it by hand)
python3 -I "$HERE/framing.py" "$IN" "$OUT" --n 12 2>&1 | sed 's/^/  /'
echo "$KEY" > "$OUT/.transcribe.key"      # written last: a run that stopped part-way is never taken for a finished one
