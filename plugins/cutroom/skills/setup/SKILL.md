---
name: setup
description: Set up the Cutting Room video editor on this Mac, one time. Use when the person says "set up the editor", "install the editor", "get the editor working", or wants to edit a video and Cutting Room is not set up yet. Cutting Room is not the AI Edit Kit (edit-my-reel); if both are on this Mac, "the editor" means Cutting Room.
allowed-tools: Bash(/bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" setup)
---
# Set up Cutting Room

The person may be nervous about anything technical. Keep every message short and plain. Never show them a command.

1. Say, in your own words, what is about to happen:
   - it downloads about 700 MB (about 900 MB if this Mac has no Google Chrome), which usually takes 3 to 8 minutes;
   - no password, nothing to click, and they can keep using the Mac;
   - everything goes into one folder of its own, and "remove the editor" takes it all away again;
   - it does not change any Python, Node or ffmpeg already on this Mac. While the plugin is on, Claude uses the editor's own copies for editing, and lends itself the ones this Mac does not have. Removing the editor undoes that too.
2. Run this, with the Bash tool's timeout set to 10 minutes (600000 ms):

   ```
   /bin/sh "${CLAUDE_PLUGIN_ROOT}/payload/tool/launcher.sh" setup
   ```
3. Read how it ended:
   - **It ends with "All set."** Tell the person it is ready and that they can say "open the editor". Add that once it is open, the page itself shows how to keep it in their Dock like any other app.
   - **Exit code 75, "still working in the background".** That is normal on a slower connection. Tell the person it is still downloading, then run the same command again. Repeat until it finishes. Nothing is lost between runs.
   - **A line starting "Setup stopped:".** Give the person that sentence as it is, and the one after it. Do not try to fix it yourself.
4. If the free AI Edit Kit is also on (you can see a skill named `edit-my-reel`), say so once, at the end: it is a separate, older editor, and with both on, Claude can pick the wrong one. Suggest they switch it off in Claude's Plugins screen, where they can switch it back on any time. Do not switch it off or remove it yourself.
5. If macOS shows a notice about a "background item", that is the editor's page; it is expected.

Rules:
- Never install anything yourself to "help": no Homebrew, no `pip`, no `npm`, no `xcode-select`, no `sudo`. Setup brings everything the editor needs. If macOS offers to install "developer tools", the answer is Not Now.
- Running setup again is always safe. It skips what is done and carries on with a half-finished download.
- If Claude asks the person for permission to run the command or to use the network, they should allow it.
