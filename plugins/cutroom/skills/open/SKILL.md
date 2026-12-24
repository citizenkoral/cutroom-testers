---
name: open
description: Open the Cutting Room editor page in the browser (your videos, the player, what to change). Use when the person says "open the editor", "show my videos", "open the review page", asks how to bookmark it, keep it in the Dock or save it as an app, or after an edit finishes and they want to watch it.
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" open)
---
# Open the editor

Run:

```
/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" open
```

It starts the page if it is not running and opens it in the person's browser. Pass on what it prints: the address, and how to get back to it later without Claude.

- **Keeping it in the Dock.** When the person asks how to save, bookmark or pin the editor, or turn it into an app: the page's Guide has the steps for their browser under "Keep it in your Dock". In Google Chrome: the three dots at the top right, then Cast, save, and share, then Install Cutting Room (some versions say Install page as app). In Safari on macOS Sonoma or newer: File, then Add to Dock. After installing from Chrome: hold Control and click the new icon in the Dock, then Options, Keep in Dock. They do these clicks themselves. It works on this Mac only.
- The page keeps running after Claude is closed, and comes back by itself after the Mac restarts.
- If it says the editor is not set up yet, offer to set it up (`/cutroom:setup`).
- If it says the page did not start, run `/cutroom:check` and go by what that says.
- The first time the person presses Start the edit or Make the changes, the page may ask them to "Connect this page to Claude, one time". They press Sign in, approve it in the browser, and come back; from then on the buttons start Claude by themselves. Nothing has to be installed. You cannot do this sign-in for them, and never ask for a password or a code.
- If they choose the Claude app instead, the page opens a new chat with one line typed in. When you are sent that line, do what it says with the editing skill.
- Never start the page any other way (no `python3 .../server.py`, no Terminal window).
