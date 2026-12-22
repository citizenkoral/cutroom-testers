---
name: update
description: Bring the Cutting Room video editor on this Mac up to the newest version of the plugin. Use when the person says "update the editor", or when a session starts with the note that Cutting Room was updated in Claude.
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" update), Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status)
---
# Update the editor

Updating has two halves:

1. **The plugin itself** is updated by Claude, in its Plugins screen (the person presses Update there; you cannot press it for them). If they have not done that, tell them where it is and stop here.
2. **This Mac's copy** is then brought in line. Run, with the timeout at 10 minutes:

   ```
   /bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" update
   ```

   It only fetches what changed, keeps the person's settings and videos, and restarts the page when no edit is running. It ends like setup does: "All set.", or exit code 75 (still working: run it again), or a "Setup stopped:" sentence to pass on as it is.

`/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" status` says which version is on this Mac.

When the update ends with "All set.", read `${CLAUDE_PLUGIN_ROOT}/CHANGELOG.md` and tell the person, in two or three plain sentences, what is new since the version they had. If they ask "what's new in the editor" at any other time, answer from that file.
