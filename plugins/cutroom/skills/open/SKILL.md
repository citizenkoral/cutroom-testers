---
name: open
description: Open the Cutting Room editor page in the browser (your videos, the player, what to change). Use when the person says "open the editor", "show my videos", "open the review page", or after an edit finishes and they want to watch it.
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" open)
---
# Open the editor

Run:

```
/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" open
```

It starts the page if it is not running and opens it in the person's browser. Pass on what it prints: the address, and how to get back to it later without Claude.

- The page keeps running after Claude is closed, and comes back by itself after the Mac restarts.
- If it says the editor is not set up yet, offer to set it up (`/cutroom:setup`).
- If it says the page did not start, run `/cutroom:check` and go by what that says.
- On a Mac that has the Claude app but no `claude` command, the page's Start the edit and Make the changes buttons open a small box titled "One step in the Claude app" with one line to paste into a chat. That is expected. When the person pastes that line to you, do what it says with the editing skill.
- Never start the page any other way (no `python3 .../server.py`, no Terminal window).
