#!/usr/bin/env python3
"""notes.py REVIEW.json list                  print every note (open first)
notes.py REVIEW.json done ID "reply"          mark a note done and say what changed (shown under the note in the page)
notes.py REVIEW.json reopen ID
notes.py REVIEW.json ask "one plain question" [--at 83.4 | --at 1:23.4] [--file] [--options "A|B"] [--keep "A"] [--v STEM]
notes.py REVIEW.json done <id> "what changed" [--heard "<words that must be audible there>"] [--frames <from>-<to>] [--unmeasured "why"]
        the page measures for itself whether a fault is gone, at the note's own moment in this edit's newest version, and
        leaves the note open when it is not. --heard and --frames add something that must also be true; they prove nothing alone
notes.py REVIEW.json propose "a preference worth keeping for every future video"     (the person approves it on the page)
                                              put a question in the review page, on the version it is about
notes.py REVIEW.json asks                     print every question with where it stands and the answer

In place of REVIEW.json, `--video /full/path/of/the/rendered.mp4` names the edit by one of its videos. Use that right
after a first edit, when the review file may not exist yet.

The review page's review file is the source of truth. `done` is how Claude closes a note after rendering the fix, so the
person sees which notes were handled and how. `ask` is how Claude asks the person something instead of leaving the
question in a summary nobody reads: a decision ("The intro says four emails and the lesson now has five, so I cut that
line. Keep it out?"), or with --file a request for something only they have (a photo, a screenshot, a screen
recording). --at is the time in that version the question is about. --options gives up to four short answers as
buttons, and --keep names the one that means "leave it as it is now" (picking it changes nothing; any other answer comes
back as a note to act on). The page picks all of this up on its next refresh."""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as S

CMDS = ("list", "done", "reopen", "ask", "asks", "propose")


def seconds(text):
    """83.4, 1:23.4 or 1:02:03 -> seconds"""
    parts = str(text).strip().split(":")
    try: vals = [float(x) for x in parts]
    except ValueError: sys.exit(f"--at wants seconds (83.4) or a time (1:23.4), not: {text}")
    t = 0.0
    for v in vals: t = t * 60 + v
    return round(t, 3)


def find_edit(path=None, video=None):
    env = os.environ.get("SHORTFORM_REVIEW_ROOTS")
    S.STATE["roots"] = (env.split(os.pathsep) if env else None) or S.RCFG.get("roots") or [os.getcwd()]
    es = S.scan(True)
    if video:
        rv = os.path.realpath(video)
        return next((x for x in es if any(os.path.realpath(v["video"]) == rv for v in x["versions"])), None)
    rp = os.path.realpath(path)
    return next((x for x in es if os.path.realpath(x["review"]) == rp), None)


def flags(args):
    """the words that are not flags, and the flags -> (words, {name: value})"""
    words, opt, i = [], {}, 0
    while i < len(args):
        a = args[i]
        if a == "--file": opt["file"] = True
        elif a in ("--at", "--options", "--keep", "--v", "--heard", "--frames", "--unmeasured", "--video"):
            if i + 1 >= len(args): sys.exit(f"{a} needs a value")
            opt[a[2:]] = args[i + 1]; i += 1
        else: words.append(a)
        i += 1
    return words, opt


def main():
    a = sys.argv[1:]
    e = None
    if len(a) >= 2 and a[0] == "--video":
        video = os.path.abspath(os.path.expanduser(a[1])); a = a[2:]
        e = find_edit(video=video)
        if not e: sys.exit(f"no edit in the review page's folders has this video: {video}")
        path = e["review"]
    else:
        if len(a) >= 2 and a[0] in CMDS and a[1] not in CMDS: a[0], a[1] = a[1], a[0]      # "done REVIEW.json ID" works too
        if not a: sys.exit(__doc__)
        path = os.path.abspath(os.path.expanduser(a[0])); a = a[1:]
    if not a or a[0] not in CMDS: sys.exit(__doc__)
    cmd, rest = a[0], a[1:]
    # the page may be saving a note to this same file right now: hold the file for the whole read-change-write (server.review_lock)
    try:
        with S.review_lock(path): act(cmd, rest, path, e)
    except S.ReviewCorrupt as ex: sys.exit(str(ex))


def act(cmd, rest, path, e):
    r = S.read_review(path)
    if not isinstance(r, dict):
        if cmd not in ("ask", "propose"): sys.exit(f"not a review file: {path}")
        e = e or find_edit(path=path)                          # a question can be the first thing ever written about an edit
        if not e: sys.exit(f"not a review file, and no edit in the review page's folders keeps its notes there: {path}")
        r = S.load_review(e)
    r.setdefault("notes", [])
    if not isinstance(r.get("asks"), list): r["asks"] = []

    if cmd == "list":
        for n in sorted(r["notes"], key=lambda n: (n.get("status") == "done", n.get("v", ""), n.get("t", 0))):
            print(f"[{n['id']}] {n.get('status', 'open'):4} {n.get('v', '?')} {S.tc(n.get('t', 0))}  {n.get('text', '')}"
                  + (f"\n       reply: {n['reply']}" if n.get("reply") else "")
                  + "".join(f"\n       file: {f.get('path')}" for f in n.get("files") or []))
        return
    if cmd == "asks":
        if not r["asks"]: print("no questions filed")
        for q in r["asks"]:
            st = q.get("status", "open")
            ans = (f"answered in note {q.get('note')}" if st == "answered" else "fine as it is, change nothing" if st == "kept"
                   else "they do not have this" if st == "skipped" else "not answered yet")
            print(f"[{q['id']}] {'file' if q.get('kind') == 'file' else 'question':8} {q.get('v', '?')}"
                  + (f" {S.tc(q['t'])}" if q.get("t") is not None else "") + f"  {q.get('text', '')}\n       -> {ans}"
                  + (f" (\"{q['answer']}\")" if q.get("answer") else ""))
        return

    e = e or find_edit(path=path)
    if cmd == "propose":
        # a preference worth keeping for every future video: the editor proposes it, the person approves it on the page,
        # and the page writes it to their preferences file. The editor never writes that file or Claude's memory itself.
        words, opt = flags(rest)
        text = re.sub(r"\s+", " ", " ".join(words)).strip()
        if not text: sys.exit("propose needs the preference in quotes, in one or two plain sentences")
        if any(q.get("kind") == "preference" and q.get("text") == text[:600] for q in r["asks"]): print("already proposed"); return
        ids = [int(q["id"][1:]) for q in r["asks"] if re.match(r"q\d+$", str(q.get("id", "")))]
        q = {"id": f"q{max(ids + [0]) + 1}", "kind": "preference", "status": "open", "text": text[:600], "created": S.now_iso(), "options": [S.PREF_YES, S.PREF_NO], "keep": S.PREF_NO}
        v = opt.get("v") or (e["versions"][-1]["stem"] if e else None)
        if v: q["v"] = v
        r["asks"].append(q); S.write_review(path, r)
        if e: S.write_brief(e, S.load_review(e))
        print(f"{q['id']}: proposed; the person decides on the review page"); return
    if cmd == "ask":
        words, opt = flags(rest)
        text = re.sub(r"\s+", " ", " ".join(words)).strip()
        if not text: sys.exit("ask needs the question in quotes")
        same = next((q for q in r["asks"] if q.get("text") == text and q.get("status", "open") == "open"), None)
        if same:
            print(f"{same['id']}: already asked, still open"); return
        ids = [int(q["id"][1:]) for q in r["asks"] if re.match(r"q\d+$", str(q.get("id", "")))]
        q = {"id": f"q{max(ids + [0]) + 1}", "kind": "file" if opt.get("file") else "question", "status": "open", "text": text[:600], "created": S.now_iso()}
        v = opt.get("v") or (e["versions"][-1]["stem"] if e else None)
        if v:
            if e and not any(x["stem"] == v for x in e["versions"]): sys.exit(f"no version named {v}; this edit has: " + ", ".join(x["stem"] for x in e["versions"]))
            q["v"] = v
        if opt.get("at") is not None: q["t"] = seconds(opt["at"])
        if opt.get("options"):
            q["options"] = [o.strip()[:48] for o in opt["options"].split("|") if o.strip()][:4]
            if opt.get("keep"):
                if opt["keep"].strip() not in q["options"]: sys.exit("--keep has to be one of the --options, spelled the same")
                q["keep"] = opt["keep"].strip()
        elif opt.get("keep"): sys.exit("--keep goes with --options")
        r["asks"].append(q)
        S.write_review(path, r)
        if e: S.write_brief(e, S.load_review(e))
        print(f"{q['id']}: asked" + (f" on {q['v']}" if q.get("v") else "") + (f" at {S.tc(q['t'])}" if q.get("t") is not None else "")
              + ("" if e else "  (this edit was not found in the review page's folders, so check the page shows it)"))
        return

    if not rest: sys.exit(__doc__)
    n = next((x for x in r["notes"] if x.get("id") == rest[0]), None)
    if not n: sys.exit(f"no note {rest[0]} in {path}")
    if cmd == "done":
        # The application measures for itself whether a fault is gone (review/verify.py): the note's own moment in the
        # version it was written on, and the same moment in this edit's newest version. Nothing the editor says or names
        # decides it. --heard and --frames only ADD something that must also be true.
        import verify as VF
        words, opt = flags(rest[1:])
        if opt.get("video"): sys.exit("--video is not taken: the page measures this edit's own newest version, never a file that is named to it.")
        hints = {}
        if opt.get("heard"): hints["heard"] = str(opt["heard"])[:200]
        if opt.get("frames") is not None:
            m = re.match(r"\s*([\d:.]+)\s*-\s*([\d:.]+)\s*$", opt["frames"])
            if not m: sys.exit("--frames takes a span in the new version, like 20.5-22.0")
            hints["frames"] = (seconds(m.group(1)), seconds(m.group(2)))
        if e and e.get("versions"): v = S.note_verdict(e, n, hints)
        else:
            asked = VF.measurable(n.get("text")) or ("word" if hints.get("heard") else "frame" if hints.get("frames") else None)
            v = {"status": "unchecked" if asked else "judgment", "kind": asked, "why": "this edit was not found in the review page's folders, so nothing could be measured" if asked else "", "checks": [], "at": S.now_iso()}
        if opt.get("unmeasured"): v["unmeasured"] = str(opt["unmeasured"])[:300]
        if hints: n["verify_hints"] = {"heard": hints.get("heard"), "frames": list(hints["frames"]) if hints.get("frames") else None}
        n["verify"] = dict(v, by="editor")
        if v["status"] == "not_fixed":
            stop = S.note_failed(n, v.get("to"))
            S.write_review(path, r)
            if e: S.write_brief(e, S.load_review(e))
            sys.exit(f"{rest[0]}: NOT CLOSED. The page measured the new version itself and it is not fixed: {v['why']}. "
                     + ("That is the second version that failed this check. Stop here: do not render again for it. Leave it open and tell the person plainly what you tried and what is still wrong."
                        if stop else "You may make one more version for it; a second failed check on this note is where you stop and tell the person."))
        n["status"] = "done"; n["done"] = S.now_iso(); n.pop("stuck", None)
        if v["status"] == "unchecked": n["pending"] = True          # closed, and waiting for the person's own look
        else: n.pop("pending", None)
        if words: n["reply"] = " ".join(words)
        rest = [rest[0]] + words
        S.write_review(path, r)
        if e: S.write_brief(e, S.load_review(e))
        print(f"{rest[0]}: done" + (f" ({n['reply']})" if n.get("reply") else "") + (". " + VF.line(v) if VF.line(v) else ""))
        return
    else:
        n["status"] = "open"; n.pop("done", None)
    S.write_review(path, r)
    if e: S.write_brief(e, S.load_review(e))                  # refresh the notes brief next to it when the edit can be found
    print(f"{rest[0]}: {n['status']}" + (f" ({n['reply']})" if n.get("reply") else ""))


if __name__ == "__main__":
    main()
