---
name: check
description: Check that the Cutting Room video editor has everything it needs on this Mac and say what to do about anything that is wrong. Use when the person says "check my setup", "is the editor working", "why is the editor not working", or after an edit fails for a reason that looks like a missing tool. This checks Cutting Room, not the AI Edit Kit (edit-my-reel).
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" check), Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" check --full), Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status)
---
# Check my setup

Run:

```
/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" check
```

It tests each piece for real (it makes a one-second video, has the Mac say a sentence and transcribes it, draws a caption with Chrome) and prints one line per piece:

- `ok` lines: fine. Do not read them all out; say that everything works.
- `FIX` lines: each one says what is wrong and the one thing to do. Pass those sentences on as they are. When the fix is "run setup again", offer to do it (`/cutroom:setup`).
- `note` lines: worth one sentence each, not a problem.

Say which version is on this Mac when you report (`/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status` prints it). If you can also see a skill named `edit-my-reel` (the free AI Edit Kit), add one sentence: it is a separate, older editor, and switching it off in Claude's Plugins screen stops Claude picking the wrong one.

If the person wants proof from start to finish, run it with `--full` (timeout 10 minutes): it also cuts, captions and renders a one-minute test video. That takes a minute or two.

Never try to repair a `FIX` by installing something yourself (no Homebrew, `pip`, `npm`, `xcode-select` or `sudo`).
