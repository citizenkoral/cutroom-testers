#!/usr/bin/env python3
"""draw.py: start one of the kit's Chrome drawing programs, here or through the review page.

An editing run started from the review page is inside a sandbox that keeps it from changing the editor's own code
(review/server.py, "an editing run cannot change the editor itself"). macOS will not start a sandbox inside a sandbox,
and Chrome needs one of its own, so Chrome cannot be started from inside a run. The page can: it is outside. When the
page has said where (EDITOR_DRAW_URL and EDITOR_DRAW_TOKEN in the environment), the drawing program is run by the page
and its result comes back here. Otherwise it is started directly, as it always was.

What the page accepts is narrow on purpose: one of the kit's own drawing programs, by name, with arguments that are
plain words or files inside the run's own project. It is not a way to run a command.

    code, out, err = draw.run(["node", "/…/render_captions.mjs", spec, outdir])
"""
import json, os, subprocess, sys, urllib.error, urllib.request

def run(cmd, cwd=None, capture=False, timeout=7200):
    """-> (exit code, what it printed, its error text). capture=False: what it printed goes to this program's own output."""
    url, tok = os.environ.get("EDITOR_DRAW_URL"), os.environ.get("EDITOR_DRAW_TOKEN")
    if not (url and tok):
        r = subprocess.run(cmd, cwd=cwd, capture_output=capture, text=True)
        return r.returncode, r.stdout or "", r.stderr or ""
    body = json.dumps({"program": cmd[1], "args": [str(x) for x in cmd[2:]], "cwd": os.path.abspath(cwd or os.getcwd())}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json", "X-Review": "1", "X-Draw-Token": tok})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: j = json.loads(r.read())
    except urllib.error.HTTPError as ex:
        try: why = json.loads(ex.read()).get("error", "")
        except ValueError: why = ""
        j = {"code": 97, "stdout": "", "stderr": f"The review page did not take this drawing request: {why or ex.reason}\n"}
    except (OSError, ValueError) as ex:
        j = {"code": 98, "stdout": "", "stderr": f"The review page's drawing worker did not answer ({ex}). Is the page still running?\n"}
    out, err = j.get("stdout") or "", j.get("stderr") or ""
    if not capture:
        sys.stdout.write(out); sys.stdout.flush(); sys.stderr.write(err); sys.stderr.flush()
    return int(j.get("code", 99)), out, err
