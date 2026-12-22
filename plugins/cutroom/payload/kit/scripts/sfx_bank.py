#!/usr/bin/env python3
"""sfx_bank.py: sound effects from earshot's shipped bank (252 sounds rendered from code: no models, no network, no credits).

  python3 scripts/sfx_bank.py list [--kind whoosh | --category ui_pop]        ids, lengths, peak times, knobs
  python3 scripts/sfx_bank.py render ID [NAME] [--dur S] [--apex S] [--pitch E5|440] [--seed N] [--peak -3]
        -> <skill>/sfx/NAME.wav (NAME defaults to the id with / -> -), peak -3 dBFS like the rest of the set
  python3 scripts/sfx_bank.py spec "ui_pop/soft?dur=0.5&pitch=E5"            -> path of the cached render (what assemble.py calls)

A plan uses a bank sound directly: "sfx": "earshot:ui_pop/soft" on an overlay, or "earshot:whoosh_fast/crisp?dur=0.6&apex=0.25",
or remaps a whole role: "sfx_map": {"pop": "earshot:ui_pop/soft", "tick": "earshot:fit/tick/domino"}. Renders are cached
in <skill>/sfx/bank/ by their spec. Needs config.json "earshot_python" (the venv of https://github.com/Leonxlnx/earshot).
"""
import hashlib, json, os, re, subprocess, sys
SCRIPTS = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCRIPTS)
import skillconfig
SFX_DIR = os.path.join(os.path.dirname(SCRIPTS), "sfx"); CACHE = os.path.join(SFX_DIR, "bank")
KNOBS = ("dur", "apex", "pitch", "seed", "peak", "weight")

def python():
    """the earshot venv's python, or an explanation"""
    p = skillconfig.earshot_python()
    if not p: raise RuntimeError(f"earshot is not installed: set config.json earshot_python (see INSTALL.md, optional extras); looked at {skillconfig.CFG.get('earshot_python')}")
    return p

def parse_spec(spec):
    """'ui_pop/soft?dur=0.5&pitch=E5' -> ('ui_pop/soft', {'dur': '0.5', 'pitch': 'E5'})"""
    sid, _, q = spec.partition("?"); knobs = {}
    for kv in filter(None, q.split("&")):
        k, _, v = kv.partition("=")
        if k not in KNOBS: raise ValueError(f"unknown knob {k!r} in {spec!r} (knobs: {', '.join(KNOBS)})")
        knobs[k] = v
    if not re.fullmatch(r"[a-z0-9_.]+(/[a-z0-9_.]+)+", sid): raise ValueError(f"not a bank id: {sid!r} (python3 scripts/sfx_bank.py list)")
    return sid, knobs

def render(sid, out, knobs=None, peak=-3.0):
    """render one bank sound to out (wav, 48 kHz) and return earshot's measured meta (onset / peak / end seconds)"""
    knobs = dict(knobs or {}); knobs.setdefault("peak", str(peak))
    cmd = [python(), "-m", "earshot", "sfx", "render", sid, "-o", out, "--json"]
    for k, v in knobs.items(): cmd += [f"--{k}", str(v)]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else f"earshot sfx render {sid} failed")
    try: return json.loads(r.stdout)
    except ValueError: return {}

def spec_path(spec):
    """the cached wav for a spec, rendered on first use"""
    sid, knobs = parse_spec(spec)
    key = hashlib.md5(json.dumps([sid, knobs], sort_keys=True).encode()).hexdigest()[:8]
    out = os.path.join(CACHE, f"{sid.replace('/', '-')}-{key}.wav")
    if not os.path.exists(out): render(sid, out, knobs)
    return out

def _meta_line(meta):
    m = meta.get("measured") or meta.get("audit") or meta
    bits = [f"{k} {m[k]:.3f}s" for k in ("onset_s", "peak_s", "end_s") if isinstance(m.get(k), (int, float))]
    return "; ".join(bits) if bits else ""

def main(a):
    if not a or a[0] in ("-h", "--help"): sys.exit(__doc__)
    if a[0] == "list":
        os.execv(python(), [python(), "-m", "earshot", "sfx", "list"] + a[1:])
    if a[0] == "spec":
        print(spec_path(a[1])); return
    if a[0] == "render":
        rest = a[1:]; sid = rest.pop(0); knobs = {}
        name = rest.pop(0) if rest and not rest[0].startswith("--") else sid.replace("/", "-")
        while rest:
            k = rest.pop(0).lstrip("-"); knobs[k] = rest.pop(0)
        out = os.path.join(SFX_DIR, f"{name}.wav"); meta = render(sid, out, knobs)
        print(f"{out}  ({_meta_line(meta)})" if _meta_line(meta) else out); return
    sys.exit(f"sfx_bank.py: unknown command {a[0]!r}\n{__doc__}")

if __name__ == "__main__": main(sys.argv[1:])
