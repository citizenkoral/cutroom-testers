---
name: update
description: Get the newest version of the Cutting Room video editor and put it on this Mac, in one step. Use when the person says "update the editor", asks whether there is a newer version, or when a session starts with the note that Cutting Room was updated in Claude.
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" update), Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status)
---
# Update the editor

Run this, with the timeout at 10 minutes:

```
/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" update
```

It does everything: refreshes Claude's list of versions, has Claude install the newest one, and brings this Mac's copy in line. It only fetches what changed, keeps the person's settings and videos, and restarts the page when no edit is running. It ends with "All set.", or exit code 75 (still working: run it again), or a "Setup stopped:" sentence to pass on as it is.

- **"Could not check for a newer version"**: pass on the reason and the by-hand steps it prints. Do not say the editor is up to date, because nobody knows. The rest of the update still ran.
- **"is the newest version"**: only then say they are up to date.
- **It printed "What is new"**: tell the person the version they are on now and, in two or three plain sentences, what is new. Then say to quit Claude with Cmd+Q and open it again, and to use a new chat, because this chat still has the older instructions.

An update never touches the person's settings, Library, styles, My Graphics folder or videos. If the output says that changed files were saved, pass that on: someone had changed the editor's own files, the update replaced them, and the person's copies are in the folder it names. Offer to turn them into a graphic of their own in My Graphics, so the next update leaves it alone. Never copy the saved files back over the editor's files.

`/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status` says which version is on this Mac. If they ask "what's new in the editor" at any other time, answer from `${CLAUDE_PLUGIN_ROOT}/CHANGELOG.md`.
