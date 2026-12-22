"""quick.py: notes the page can carry out by itself, with no editing session.

"Make the captions bigger and take out the punch-ins" changes numbers in a plan. Nothing in it needs judgement, so
nothing in it needs an AI session: before December 17 2026 that note cost a full run (70 to 111 s and $1.56 to $3.36 at
list prices on the measured reel) to change `captions.size` and two `zoom` values.

  read(text, t=None)   a note's words -> ([op, ...], "") when EVERY part of the note is one of the changes below,
                       else (None, why). Nothing is half-read: one part that is not understood and the whole note goes
                       to the editor as before.
  apply(P, op, ctx)    one op on a plan (in place) -> one friendly sentence for the person (no pixel sizes, no
                       decibels unless they used them); the exact numbers go in op["detail"] for the history. Raises Cannot when the
                       change does not fit this plan (no music to turn down, no punch-ins to remove, a caption style
                       that sets its own size). A Cannot also sends the note to the editor.

This file reads phrases; it does not interpret. A phrase is on the list or it is not. When in doubt it is not: "make the
text bigger" is not read (which text?), "more zoom" is not read (stronger, or more of them?), a colour that is not
white, black, a hex code or "brand colour" is not read (which yellow?).

What each change does, so the reply can say it in numbers:
  caption_size   x1.2 (a little: x1.1, much: x1.35); smaller x0.85 (x0.92, x0.72); or the percent or size written.
                 The longest pair of words a caption may hold shrinks in step, so a caption that fitted on one line
                 still does; a size at which the longest single word would not fit is lowered to one where it does.
  caption_color  the caption colour (and the text colour when the two were the same)
  caption_move   up or down by 6% of the frame height (a little: 3%, much: 10%); the render's face check still applies
  caption_place  a named place: the bottom (10% of the frame height up from the bottom edge), the middle (45%), the top (78%)
  captions_off   no captions
  zoom_remove    every punch-in goes back to the plan's base framing; pushes (zoom_to) go too
  zoom_scale     every punch-in keeps its place and is half as strong (softer) or half as strong again (stronger)
  music_gain     6 dB down or up (a little: 3, much: 10), or the dB written
  music_remove   no music bed
  clear          every item of one kind: b-roll, sound effects, graphics (graphics: only when there is no end card to
                 wonder about)
  cut_sentence   the sentence being said at the note's time
  remove_at      the one graphic, or the one b-roll clip, on screen at the note's time
"""
import math, re

PLAN_OPS = ("caption_size", "caption_color", "caption_move", "caption_place", "captions_off", "zoom_remove", "zoom_scale", "music_gain", "music_remove", "clear")
TIME_OPS = ("cut_sentence", "remove_at")                           # these need the note's time; the page turns them into its own cut/remove changes


class Cannot(ValueError):
    """this change does not fit this plan: the note goes to the editor"""


# ------------------------------------------------------------------ reading
POLITE = re.compile(r"^(?:(?:please|pls|can you|could you|would you|let'?s|i(?:'d| would) like (?:you )?to|i want (?:you )?to|just|also|then|and)\s+)+")
REASONS = [re.compile(p) for p in (
    r"\s+so (?:that )?the (?:framing|shot|picture|frame|camera) (?:stays|is|remains|holds) (?:steady|still|the same|constant)$",
    r"\s+so (?:that )?(?:they are|they're|it is|it's|they're all|they are all) (?:easier to read|easy to read|readable|legible)$",
    r"\s+so (?:that )?(?:i|we|you|people|viewers) can (?:read (?:them|it)|hear me|hear (?:the )?(?:voice|words))(?: better| more easily)?$",
    r"\s+(?:please|pls|thanks|thank you)$")]
SPLIT = re.compile(r"\s*(?:[.;!\n]+|,\s*and\s+|\s+and\s+(?:also\s+|then\s+)?|,\s*(?:also\s+|then\s+)?)\s*")

CAP = r"(?:the |my |those |these )?(?:captions?|subtitles?|subs)"
SMALL = r"(?:a (?:little|bit|touch|tad|hair)(?: bit)?|slightly|somewhat|just a (?:bit|touch|little))"
LARGE = r"(?:much|a lot|way|far|significantly|a good deal)"
DEG = rf"(?:(?P<small>{SMALL})|(?P<large>{LARGE}))"
DEG2 = rf"(?:(?P<small2>{SMALL})|(?P<large2>{LARGE}))"
TOO = r"(?:(?:(?P<small>a (?:little|bit|touch|tad)(?: bit)?|slightly|somewhat) |(?P<large>way|much|far) )?too)"
OFF = r"(?:remove|take out|take off|turn off|switch off|lose|drop|get rid of|kill|cut|delete|ditch)"
ZOOMS = r"(?:all )?(?:of )?(?:the |those |these )?(?:punch[- ]?ins?(?: zooms?)?|zoom[- ]?ins?|zooms|zooming|push[- ]?ins?)"
MUS = r"(?:the |my |that )?(?:background )?(?:music|music bed|music track|soundtrack|backing track|song)"
KINDS = {"b-roll": "broll", "broll": "broll", "b roll": "broll", "sound effects": "sfx", "sfx": "sfx", "sound fx": "sfx", "whooshes": "sfx",
         "graphics": "overlays", "overlays": "overlays", "on-screen graphics": "overlays", "text overlays": "overlays", "callouts": "overlays"}
KIND = "(?P<kind>" + "|".join(re.escape(k) for k in sorted(KINDS, key=len, reverse=True)) + ")"

def _deg(m):
    d = m.groupdict()
    return "small" if d.get("small") or d.get("small2") else "large" if d.get("large") or d.get("large2") else "medium"

def _size(m):
    d = m.groupdict(); bigger = (d.get("dir") in ("bigger", "larger")) if d.get("dir") else (d.get("st") in ("small", "tiny"))
    if d.get("pct"):
        pct = int(d["pct"])
        if not 1 <= pct <= 100: return None
        return {"op": "caption_size", "scale": round(1 + pct / 100, 4) if bigger else round(1 - pct / 100, 4)}
    s = {"small": (1.1, 0.92), "medium": (1.2, 0.85), "large": (1.35, 0.72)}[_deg(m)]
    return {"op": "caption_size", "scale": s[0] if bigger else s[1]}

def _px(m):
    px = int(m.group("px"))
    return {"op": "caption_size", "size": px} if 30 <= px <= 240 else None

def _color(m):
    c = m.group("col").strip()
    return {"op": "caption_color", "color": {"white": "#FFFFFF", "black": "#000000"}.get(c, c.upper() if c.startswith("#") else "brand")}

def _move(m):
    d = m.groupdict(); up = (d.get("dir") in ("up", "higher")) if d.get("dir") else (d.get("verb") == "raise") if d.get("verb") else (d.get("pos") == "low")
    return {"op": "caption_move", "frac": {"small": 0.03, "medium": 0.06, "large": 0.10}[_deg(m)] * (1 if up else -1)}

def _place(m): return {"op": "caption_place", "to": {"center": "middle", "centre": "middle"}.get(m.group("to"), m.group("to"))}

def _gain(m):
    d = m.groupdict()
    if d.get("st"): up = d["st"] in ("quiet", "soft", "low")
    elif d.get("verb"): up = d["verb"] in ("raise", "increase", "boost")
    else: up = d.get("dir") in ("louder", "up", "higher")
    if d.get("db"):
        db = float(d["db"])
        return {"op": "music_gain", "db": db if up else -db} if 0.5 <= db <= 24 else None
    return {"op": "music_gain", "db": {"small": 3.0, "medium": 6.0, "large": 10.0}[_deg(m)] * (1 if up else -1)}

RULES = [(re.compile("^(?:" + p + ")$"), f) for p, f in (
    # captions: size
    (rf"(?:make|set|have|get) {CAP} (?:{DEG} )?(?P<dir>bigger|larger|smaller)", _size),
    (rf"(?:make|set|have|get) {CAP} (?P<dir>bigger|larger|smaller) by (?P<pct>\d{{1,3}}) ?(?:%|percent)", _size),
    (rf"(?:make|set|have|get) {CAP} (?P<pct>\d{{1,3}}) ?(?:%|percent) (?P<dir>bigger|larger|smaller)", _size),
    (rf"(?:{DEG} )?(?P<dir>bigger|larger|smaller) {CAP}", _size),
    (rf"(?:increase|bump up|enlarge|raise) (?:the )?(?:size of {CAP}|(?:caption|subtitle) size)", lambda m: {"op": "caption_size", "scale": 1.2}),
    (rf"(?:decrease|reduce|shrink|lower) (?:the )?(?:size of {CAP}|(?:caption|subtitle) size)", lambda m: {"op": "caption_size", "scale": 0.85}),
    (rf"shrink {CAP}", lambda m: {"op": "caption_size", "scale": 0.85}),
    (rf"{CAP} (?:are|is|look|looks|seem|seems|feel|feels) {TOO} (?P<st>small|tiny|big|large)", _size),
    (rf"(?:make|set) (?:the )?(?:caption|subtitle) size (?:to )?(?P<px>\d{{2,3}})(?: ?px| pixels)?", _px),
    # captions: colour, place, off
    (rf"(?:make|set|change|turn) {CAP}(?: colou?r)? (?:to )?(?P<col>white|black|#[0-9a-f]{{6}}|(?:the |my )?brand colou?r)", _color),
    (rf"(?:make|set|change) (?:the )?(?:caption|subtitle) colou?r (?:to )?(?P<col>white|black|#[0-9a-f]{{6}}|(?:the |my )?brand colou?r)", _color),
    (rf"(?:move|nudge|shift|bring|put|push) {CAP} (?:{DEG} )?(?P<dir>up|down|higher|lower)(?: {DEG2})?", _move),
    (rf"(?P<verb>raise|lower) {CAP}(?: {DEG2})?", _move),
    (rf"(?:move|put|place|set|keep|have) {CAP} (?:to|at|near|on|in) the (?P<to>top|bottom|middle|center|centre)(?: of the (?:screen|frame|video|picture))?", _place),
    (rf"{CAP} (?:at|on|to|in) the (?P<to>top|bottom|middle|center|centre)(?: of the (?:screen|frame|video|picture))?", _place),
    (rf"{CAP} (?:are|is|sit|sits) {TOO} (?P<pos>low|high)", _move),
    (rf"{OFF} (?:all )?(?:of )?{CAP}", lambda m: {"op": "captions_off"}),
    (rf"(?:no|without) {CAP}", lambda m: {"op": "captions_off"}),
    # punch-in zooms
    (rf"{OFF} {ZOOMS}", lambda m: {"op": "zoom_remove"}),
    (rf"(?:stop|no|without) {ZOOMS}", lambda m: {"op": "zoom_remove"}),
    (rf"(?:tone down|soften|reduce|ease(?: up on| off)?|dial (?:down|back)|calm(?: down)?|lessen) {ZOOMS}", lambda m: {"op": "zoom_scale", "scale": 0.5}),
    (rf"(?:make )?{ZOOMS} (?:more subtle|subtler|softer|gentler|smaller|less (?:aggressive|strong|intense|noticeable|dramatic))", lambda m: {"op": "zoom_scale", "scale": 0.5}),
    (rf"less zoom(?:ing)?", lambda m: {"op": "zoom_scale", "scale": 0.5}),
    (rf"(?:make )?{ZOOMS} (?:stronger|bigger|more (?:noticeable|dramatic|aggressive|obvious))", lambda m: {"op": "zoom_scale", "scale": 1.5}),
    # music
    (rf"{OFF} {MUS}", lambda m: {"op": "music_remove"}),
    (rf"(?:no|without) {MUS}", lambda m: {"op": "music_remove"}),
    (rf"(?:make |turn |bring |take |get )?{MUS} (?:{DEG} )?(?P<dir>quieter|softer|lower|down|louder|up|higher)(?: (?:by )?(?P<db>\d{{1,2}}(?:\.\d)?) ?db)?(?: {DEG2})?", _gain),
    (rf"(?:turn|bring|take) (?P<dir>down|up) {MUS}(?: (?:by )?(?P<db>\d{{1,2}}(?:\.\d)?) ?db)?(?: {DEG2})?", _gain),
    (rf"(?P<verb>lower|reduce|raise|increase|boost) {MUS}(?: volume| level)?(?: (?:by )?(?P<db>\d{{1,2}}(?:\.\d)?) ?db)?(?: {DEG2})?", _gain),
    (rf"{MUS}(?: is|'s| sounds| feels)? {TOO} (?P<st>loud|quiet|soft|low)", _gain),
    # every item of one kind
    (rf"{OFF} (?:all )?(?:of )?(?:the )?{KIND}", lambda m: {"op": "clear", "list": KINDS[m.group("kind")]}),
    (rf"(?:no|without) {KIND}", lambda m: {"op": "clear", "list": KINDS[m.group("kind")]}),
    # at the note's time
    (rf"{OFF} this (?:sentence|line)", lambda m: {"op": "cut_sentence"}),
    (rf"{OFF} this (?P<what>graphic|overlay|card|callout|b-?roll|b-?roll clip|clip)", lambda m: {"op": "remove_at", "list": "broll" if "roll" in m.group("what") or m.group("what") == "clip" else "overlays"}),
)]

def clauses(text):
    t = re.sub(r"\s+", " ", str(text or "").replace("’", "'").lower()).strip().strip(".!,; ")
    return [c for c in (x.strip().strip(".!,; ") for x in SPLIT.split(t)) if c]

def read(text, t=None):
    """a note's words -> ([op, ...], "") if every part is a change this file knows, else (None, the part that is not)"""
    parts = clauses(text)
    if not parts: return None, "the note is empty"
    if len(parts) > 6: return None, "the note asks for many things"
    ops = []
    for c in parts:
        c = POLITE.sub("", c)
        for rs in REASONS: c = rs.sub("", c)
        op = None
        for rx, make in RULES:
            m = rx.match(c)
            if m: op = make(m); break
        if not op: return None, f"not a change the page makes by itself: \"{c}\""
        if op["op"] in TIME_OPS and t is None: return None, "the note has no time"
        ops.append(op)
    kinds = [(o["op"], o.get("list")) for o in ops]
    if len(set(kinds)) < len(kinds): return None, "the note asks for the same kind of change twice"
    return ops, ""


# ------------------------------------------------------------------ course lessons
# A lesson is not a plan file the page can edit: its next version is made by the lesson kit's next_version.py from a
# short list of changes. These are the lesson notes read here. Same rule as above: a phrase is on the list or the whole
# note goes to the editor. Times are of the version the note was written on.
#   no_title       the opening title card goes
#   replace_text   words on a designed graphic: one place (the engine stops if they are in more than one), or everywhere
#   cut_edit       the stretch between two stated times
#   pause          the pause at the note's time becomes 0.3 s, or the length written
#   drop_scene     the one designed graphic on screen at the note's time; the camera fills its place
LESSON_OPS = ("no_title", "replace_text", "cut_edit", "pause", "drop_scene")
QO, QC = "[\"\u201c'\u2018]", "[\"\u201d'\u2019]"
CLOCK = r"(\d{1,2}):(\d\d(?:\.\d+)?)"
SECS = r"(?:(?P<half>half a second)|(?P<sec>\d+(?:\.\d+)?|\.\d+) ?(?:s|sec|secs|second|seconds))"
LESSON_WHOLE = [(re.compile(p, re.I), f) for p, f in (
    (rf"^(?:change|replace|swap) (?:the (?:text|words?|line) )?{QO}(?P<old>[^\"\u201c\u201d]+?){QC} (?:to|with|for) {QO}(?P<new>[^\"\u201c\u201d]+?){QC}"
     rf"(?P<all> everywhere| every time| throughout| (?:in|on) every (?:graphic|card|slide)| (?:in|on) all (?:the )?(?:graphics|cards|slides))?$",
     lambda m, t: {"op": "replace_text", "old": m.group("old").strip(), "new": m.group("new").strip(), **({"all": True} if m.group("all") else {})}),
    (rf"^{OFF} (?:everything |the (?:part|section|bit|stretch) )?(?:from |between ){CLOCK} (?:to|and|until|through|-|\u2013) {CLOCK}$",
     lambda m, t: {"op": "cut_edit", "from": int(m.group(1)) * 60 + float(m.group(2)), "to": int(m.group(3)) * 60 + float(m.group(4))}),
)]
LESSON_RULES = [(re.compile("^(?:" + p + ")$"), f) for p, f in (
    (rf"{OFF} (?:the |that |this )?(?:opening |intro |main )?title(?: card| slide| screen)?|no (?:opening )?title(?: card)?",
     lambda m, t: {"op": "no_title"}),
    (rf"(?:tighten|shorten|trim|close up|cut down) (?:the |this |that )?(?:pause|gap|dead air|silence)(?: here| there| at this point)?(?: to {SECS})?",
     lambda m, t: {"op": "pause", "at": t, "seconds": 0.5 if m.group("half") else float(m.group("sec")) if m.group("sec") else 0.3, "exact": bool(m.group("half") or m.group("sec"))}),
    (rf"{OFF} (?:this|that|the) (?:graphic|card|slide|sticky(?: note)?|quote(?: card)?|text card|list|chart)(?: here| there)?",
     lambda m, t: {"op": "drop_scene", "at": t}),
)]

def read_lesson(text, t=None):
    """a note on a course lesson -> ([change, ...], "") if every part is on the list above, else (None, why)"""
    whole = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".!").strip()
    if not whole: return None, "the note is empty"
    bare = POLITE.sub("", whole.lower()) and whole[len(whole) - len(POLITE.sub("", whole.lower())):]      # the politeness goes, the capitals of the words to put on screen stay
    for rx, make in LESSON_WHOLE:
        m = rx.match(bare)
        if m:
            op = make(m, t)
            if op["op"] == "cut_edit" and not op["to"] - op["from"] > 0: return None, "the second time is not after the first"
            return [op], ""
    for rx, make in LESSON_RULES:                                 # the whole note as one change first: "to 0.4 seconds" has a full stop in it that is not the end of a sentence
        m = rx.match(POLITE.sub("", whole.lower()))
        if m:
            op = make(m, t)
            return (None, "the note has no time") if "at" in op and t is None else ([op], "")
    parts = clauses(text)
    if len(parts) > 4: return None, "the note asks for many things"
    ops = []
    for c in parts:
        c = POLITE.sub("", c)
        for rs in REASONS: c = rs.sub("", c)
        op = None
        for rx, make in LESSON_RULES:
            m = rx.match(c)
            if m: op = make(m, t); break
        if not op: return None, f"not a lesson change the page makes by itself: \"{c}\""
        if "at" in op and t is None: return None, "the note has no time"
        ops.append(op)
    if len({o["op"] for o in ops}) < len(ops): return None, "the note asks for the same kind of change twice"
    return ops, ""

def lesson_said(op):
    """one friendly sentence for the person about a lesson change that was carried out"""
    tc = lambda x: f"{int(x) // 60}:{int(x) % 60:02d}"
    if op["op"] == "no_title": return "The opening title card is gone."
    if op["op"] == "replace_text": return f"\"{op['old']}\" now reads \"{op['new']}\"" + (" everywhere it appeared." if op.get("all") else ".")
    if op["op"] == "cut_edit": return f"The part from {tc(op['from'])} to {tc(op['to'])} is cut."
    if op["op"] == "pause": return f"That pause is {op['seconds']:g} s now." if op.get("exact") else "That pause is shorter now."
    if op["op"] == "drop_scene": return "That graphic is gone. You are on camera there instead."
    return ""

def lesson_order_ok(ops):
    """a graphic named by its time must not sit after a cut made in the same round: the cut would move it and the time
    could then point at its neighbour. Rounds like that go to the editor."""
    cuts = [o["at"] if o["op"] == "pause" else o["from"] for o in ops if o["op"] in ("pause", "cut_edit")] + ([0.0] if any(o["op"] == "no_title" for o in ops) else [])
    return not any(o["op"] == "drop_scene" and any(c <= o["at"] for c in cuts) for o in ops)


# ------------------------------------------------------------------ doing
def _db(g): return 20 * math.log10(max(g, 1e-6))

def base_zoom(segs):
    """the framing most of the video sits at -> zoom. A punch-in is a take closer than that."""
    full = [round(float(s.get("zoom", 1.0)), 3) for s in segs if s.get("layout") != "split"]
    if not full: return 1.0
    return min(set(full), key=lambda z: (-full.count(z), z))

def apply(P, op, ctx=None):
    """one op on the plan P (changed in place) -> one sentence saying what changed. ctx: {"W", "H", "cap_size", "margin_v", "texts"}"""
    ctx = ctx or {}; kind = op["op"]; W, H = int(ctx.get("W") or P.get("width") or 1080), int(ctx.get("H") or P.get("height") or 1920)
    if kind in ("caption_size", "caption_color", "caption_move", "caption_place", "captions_off"):
        cap = P.get("captions")
        if not isinstance(cap, dict) or cap.get("enabled") is False: raise Cannot("this version has no captions")
        if kind == "captions_off":
            cap["enabled"] = False; op["detail"] = "captions.enabled: false"; return "Captions are off for this version."
        if kind == "caption_size":
            old = cap.get("size") or ctx.get("cap_size")
            if not isinstance(old, (int, float)) or isinstance(cap.get("style"), str): raise Cannot("this caption style sets its own size")
            new = int(op["size"]) if op.get("size") else int(round(old * float(op["scale"])))
            upper = cap.get("upper", True) and not cap.get("lower"); per = 0.68 if upper else 0.60      # an extra-bold face: width of one letter, in sizes
            longest = max([len(str(x)) for x in ctx.get("texts") or []] + [1]); room = 0.86 * W
            fit = int(room / (per * longest)); floor = int(round(30 * W / 1080)); note = ""
            if new > fit and new > old:
                new, note = max(fit, int(old)), " That is as big as they can go and still keep your longest word on one line."
            new = max(floor, min(new, int(round(240 * W / 1080))))
            if new == int(old): raise Cannot("the captions are already as big as fits on one line" if float(op.get("scale", 2)) > 1 or op.get("size") else "the captions are already at the smallest size")
            cap["size"] = new
            if new > old:                                          # a pair that fitted on one line still has to
                mc = int(cap.get("max_chars", 16)); cap["max_chars"] = max(6, min(mc, int(mc * old / new)))
            pct = abs(round((new / old - 1) * 100)); op["detail"] = f"caption size {int(old)} to {new}" + (f", widest pair {cap['max_chars']} characters" if new > old else "")
            return f"Your captions are about {pct}% {'bigger' if new > old else 'smaller'} now.{note}"
        if kind == "caption_color":
            col = op["color"]
            if col == "brand":
                col = str((P.get("brand") or {}).get("color") or ctx.get("brand_color") or "")
                if not re.match(r"^#[0-9A-Fa-f]{6}$", col): raise Cannot("no brand colour is set for this edit")
            old = str(cap.get("color") or ""); png = cap.get("png") if isinstance(cap.get("png"), dict) else None
            text = str(png.get("text") or "") if png else ""
            if text and old and text.lower() != old.lower(): raise Cannot("these captions have two colours (the words and the highlight): say which one")
            if old.lower() == col.lower(): raise Cannot("the captions are already that colour")
            cap["color"] = col.upper()
            if png is not None and text: png["text"] = col.upper()
            op["detail"] = f"caption colour {old.upper() or '?'} to {col.upper()}"
            name = {"#FFFFFF": "white", "#000000": "black"}.get(col.upper(), "your brand colour" if op["color"] == "brand" else "the colour you asked for")
            return f"Your captions are {name} now."
        if kind == "caption_place":
            new = int(round({"bottom": 0.10, "middle": 0.45, "top": 0.78}[op["to"]] * H)); mv = cap.get("margin_v", "auto")
            if isinstance(mv, (int, float)) and abs(new - mv) < 0.02 * H: raise Cannot(f"the captions already sit at the {op['to']}")
            cap["margin_v"] = new; op["detail"] = f"caption position {mv} to {new} px from the bottom ({op['to']})"
            return f"Your captions sit at the {op['to']} now."
        mv = cap.get("margin_v", "auto")
        if mv == "auto": mv = ctx.get("margin_v")
        if not isinstance(mv, (int, float)): raise Cannot("where these captions sit is worked out during the render")
        new = int(round(max(0.04 * H, min(0.86 * H, mv + float(op["frac"]) * H))))
        if new == int(mv): raise Cannot("the captions cannot go any further that way")
        cap["margin_v"] = new
        op["detail"] = f"caption position {int(mv)} to {new} px from the bottom"; step = abs(float(op["frac"]))
        return f"Your captions sit {'a little ' if step < 0.05 else 'quite a bit ' if step > 0.08 else ''}{'higher' if new > mv else 'lower'} now."
    if kind in ("zoom_remove", "zoom_scale"):
        segs = P.get("segments") or []; base = base_zoom(segs); n = 0
        for s in segs:
            if s.get("layout") == "split": continue
            z = float(s.get("zoom", 1.0)); zt = s.get("zoom_to")
            if z <= base + 1e-6 and not zt: continue
            n += 1
            if kind == "zoom_remove":
                s["zoom"] = base; s.pop("zoom_to", None); s.pop("ramp", None)
            else:
                k = float(op["scale"]); s["zoom"] = round(base + (max(z, base) - base) * k, 3)
                if zt: s["zoom_to"] = round(s["zoom"] + (float(zt) - z) * k, 3)
        if not n: raise Cannot("this version has no punch-in zooms")
        what = "punch-in zoom" + ("" if n == 1 else "s"); op["detail"] = f"{n} {what} " + (f"set to the base framing ({base:g})" if kind == "zoom_remove" else f"scaled by {float(op['scale']):g}")
        if kind == "zoom_remove": return f"The {what} {'is' if n == 1 else 'are'} gone, so the shot stays steady from start to finish."
        return f"The {what} {'is' if n == 1 else 'are'} {'gentler now, about half as strong' if float(op['scale']) < 1 else 'stronger now'}."
    if kind in ("music_gain", "music_remove"):
        mus = P.get("music")
        if not isinstance(mus, dict) or not mus.get("file"): raise Cannot("this version has no music")
        if kind == "music_remove":
            P.pop("music"); op["detail"] = "music removed"; return "The music is gone from this version."
        old = float(mus.get("gain", 0.09)); new = round(max(0.003, min(0.5, old * 10 ** (float(op["db"]) / 20))), 4)
        if abs(new - old) < 1e-4: raise Cannot("the music cannot go any further that way")
        mus["gain"] = new
        d = abs(_db(new) - _db(old)); op["detail"] = f"music {round(d, 1)} dB {'up' if new > old else 'down'}, now {round(_db(new))} dB"
        return f"The music is {'a little ' if d < 4.5 else 'much ' if d > 8 else ''}{'louder' if new > old else 'quieter'} now."
    if kind == "clear":
        lst = op["list"]
        if lst == "sfx":
            n = len(P.get("sounds") or [])
            for name in ("overlays", "broll", "text_behind", "treatments"):
                for it in P.get(name) or []:
                    if isinstance(it, dict) and it.get("sfx"): n += 1; it["sfx"] = None
            if not n and P.get("sfx") in (False, None): raise Cannot("this version has no sound effects")
            P["sounds"] = []; P["sfx"] = False; op["detail"] = f"{n} sound effects removed, automatic sounds off"
            return "The sound effects are gone from this version."
        items = P.get(lst) or []
        if not items: raise Cannot("this version has no " + ("b-roll" if lst == "broll" else "graphics"))
        if lst == "overlays" and any(isinstance(it, dict) and it.get("type") == "endcard" for it in items): raise Cannot("there is an end card among the graphics: say whether it goes too")
        P[lst] = []
        name = "b-roll clip" if lst == "broll" else "graphic"
        op["detail"] = f"{len(items)} {name}{'' if len(items) == 1 else 's'} removed"
        return f"{'The ' + name + ' is' if len(items) == 1 else 'All ' + str(len(items)) + ' ' + name + 's are'} gone from this version."
    raise Cannot(f"unknown change {kind}")

def sentence_at(words, t):
    """the sentence being said at t on the edited timeline -> (first word index, last word index), or None between sentences"""
    i = next((k for k, w in enumerate(words) if w["s"] - 0.15 <= t <= w["e"] + 0.15), None)
    if i is None: return None
    end = lambda k: bool(re.search(r"[.!?][\"')\]]*$", str(words[k]["w"])))
    a = i
    while a > 0 and not end(a - 1): a -= 1
    b = i
    while b < len(words) - 1 and not end(b): b += 1
    if not end(b) and b == len(words) - 1 and a == 0: return None      # a transcript with no punctuation: there is no "this sentence"
    return a, b
