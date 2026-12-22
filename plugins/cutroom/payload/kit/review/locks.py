#!/usr/bin/env python3
"""locks.py: see, apply or clear what protects approved versions. Nothing here runs by itself.

  locks.py status            every approved version the page knows, and whether it has a marker and a file lock (changes nothing)
  locks.py mark              give every approved version its marker (for versions approved before markers existed)
  locks.py mark --lock       the marker and the file lock (the "file" way; see review.lock_approved in review/server.py)
  locks.py clear             take every marker away, and every file lock the page put on
  locks.py clear --all-locks also unlock approved videos locked some other way (by hand in Finder)

`clear` is the rollback: after it, every approved video is an ordinary file again and an older copy of the editor
behaves exactly as it did. Approvals themselves live in the review files and are not touched by any of these.
It looks in the folders the review page looks in (the settings file, or SHORTFORM_REVIEW_ROOTS)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as S

def approved_versions():
    env = os.environ.get("SHORTFORM_REVIEW_ROOTS")
    S.STATE["roots"] = (env.split(os.pathsep) if env else None) or S.RCFG.get("roots") or [os.getcwd()]
    for e in S.scan(True, wait=120):
        try: ap = (S.load_json(e["review"], {}) or {}).get("approved") or {}
        except (OSError, ValueError): ap = {}
        for v in e.get("versions") or []:
            if ap.get(v["stem"]) and v.get("video") and os.path.isfile(v["video"]): yield e["name"], v["stem"], v["video"]

def main():
    a = sys.argv[1:]; cmd = a[0] if a and not a[0].startswith("-") else "status"
    if cmd not in ("status", "mark", "clear"): sys.exit(__doc__)
    n = changed = 0
    for name, stem, path in approved_versions():
        n += 1; has, locked = os.path.exists(S.approved_marker(path)), S.sealed(path)
        if cmd == "status":
            print(f"{stem:44} marker {'yes' if has else 'no ':3}  file lock {'yes' if locked else 'no'}   {path}"); continue
        if cmd == "mark":
            want_lock = "--lock" in a
            if has and (locked or not want_lock): continue
            got = S.mark_approved(path, True, mode="file" if want_lock else "guard"); changed += 1
            print(f"marked {stem}" + (" and locked" if got["locked"] else ""))
        else:
            if not has and not locked: continue
            S.mark_approved(path, False)
            if "--all-locks" in a and S.sealed(path): S.seal(path, False)
            changed += 1; print(f"cleared {stem}" + ("  (still locked: not locked by the page; add --all-locks)" if S.sealed(path) else ""))
    print(f"{n} approved version{'' if n == 1 else 's'}" + ("" if cmd == "status" else f", {changed} changed"))

if __name__ == "__main__":
    main()
