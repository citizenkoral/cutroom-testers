---
name: remove
description: Remove the Cutting Room video editor from this Mac (its tools, speech model and settings), leaving the person's videos alone. Use when the person says "remove the editor", "uninstall the editor", or "delete the editor".
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" remove)
---
# Remove the editor

This deletes things, so the person decides, not you.

1. Run this first. It removes nothing; it only says what would go and what would stay:

   ```
   /bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" remove
   ```
2. Tell the person, in plain words, what it listed: the editor's own folder (the tools, the speech model, their settings) and the page that runs in the background would be removed; their videos and edits would not be touched. Ask whether to go ahead.
3. Only after a clear yes from the person in this chat, run:

   ```
   /bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" remove --yes
   ```
4. Pass on what it says. The last step is theirs: removing the plugin itself in Claude's Plugins screen.

Never delete anything by hand instead (no `rm`), and never touch the Edits folder.
