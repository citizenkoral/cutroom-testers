#!/usr/bin/env python3
"""publish.py: a render reaches its real name only when it is whole.

Every final encode writes to a hidden temporary file beside the deliverable (rendering_path), and publish() moves it
into place only after ffprobe can read it back: a picture stream with frames, sound when sound was expected, and a
length close to the one planned. Until then the previous file of that name is untouched, so an interrupted render, a
full disk or a broken filter graph can never destroy the last good version. The move is os.replace: one step, on the
same folder, so a reader sees the old file or the new one and never half of either.
"""
import json, os, subprocess

class RenderInvalid(Exception):
    """the freshly encoded file is not fit to publish"""

def rendering_path(out):
    """where the encode writes while it runs: hidden (the review page skips dot files), same folder, same extension"""
    d, n = os.path.split(os.path.abspath(out)); stem, ext = os.path.splitext(n)
    return os.path.join(d, f".{stem}.rendering{ext or '.mp4'}")

def inspect(path):
    """-> {"dur", "frames", "video", "audio", "audio_rate"} for a media file; raises RenderInvalid when it cannot be read"""
    if not os.path.isfile(path) or os.path.getsize(path) == 0: raise RenderInvalid(f"{os.path.basename(path)} is missing or empty")
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], capture_output=True, text=True)
    try: j = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError: j = None
    if not j: raise RenderInvalid(f"ffprobe cannot read {os.path.basename(path)}: {(r.stderr or '').strip()[:200]}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in j.get("streams", []) if s.get("codec_type") == "audio"), None)
    try: dur = float((j.get("format") or {}).get("duration") or 0)
    except ValueError: dur = 0.0
    frames = int((v or {}).get("nb_frames") or 0) if v else 0
    return {"dur": dur, "frames": frames, "video": v is not None, "audio": a is not None, "audio_rate": int(a.get("sample_rate") or 0) if a else 0}

def validate(path, want_dur=None, need_audio=True, tolerance=0.10):
    """raise RenderInvalid unless the file has picture, sound if expected, and is within `tolerance` (and 0.5 s) of the planned length"""
    i = inspect(path)
    if not i["video"]: raise RenderInvalid("it has no picture stream")
    if i["dur"] <= 0: raise RenderInvalid("its length reads as zero")
    if need_audio and not i["audio"]: raise RenderInvalid("it has no sound stream")
    if want_dur and abs(i["dur"] - want_dur) > max(0.5, tolerance * want_dur):
        raise RenderInvalid(f"it is {i['dur']:.2f} s long and the plan is {want_dur:.2f} s")
    return i

def discard(tmp):
    try:
        if tmp and os.path.exists(tmp): os.remove(tmp)
    except OSError: pass

def approved(out):
    """has the review page marked this video as approved? (a small hidden file beside it; see review/server.py)"""
    d, n = os.path.split(os.path.abspath(out)); return os.path.exists(os.path.join(d, f".{n}.approved"))

APPROVED = ("{name} is an approved version, and an approved version is never replaced. Render the next version instead: "
            "give the plan a new output name (the approved file was left untouched)")

def refuse_if_approved(out):
    """call before a long render: stop now, with the reason, instead of after the minutes are spent"""
    if os.path.exists(out) and approved(out): raise RenderInvalid("render not started: " + APPROVED.format(name=os.path.basename(out)))

def publish(tmp, out, want_dur=None, need_audio=True):
    """validate the finished encode, then move it over the deliverable in one step. On any problem the temporary file is
    removed, the previous deliverable is left exactly as it was, and RenderInvalid says why."""
    try: info = validate(tmp, want_dur, need_audio)
    except RenderInvalid as ex:
        discard(tmp)
        had = "the earlier version of that file was left untouched" if os.path.exists(out) else "no file was published"
        raise RenderInvalid(f"render not published: {ex} ({had})")
    if os.path.exists(out) and approved(out):
        discard(tmp); raise RenderInvalid("render not published: " + APPROVED.format(name=os.path.basename(out)))
    try: os.replace(tmp, out)
    except PermissionError:                                       # locked (review.lock_approved "file", or locked by hand in Finder)
        discard(tmp); raise RenderInvalid("render not published: " + APPROVED.format(name=os.path.basename(out)))
    return info
