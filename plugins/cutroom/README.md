# Cutting Room

A video editor that runs inside Claude on your own Mac. Drop in a talking-head video, watch the cut, say what to change.
The cutting, the transcript and the captions are made on your Mac, and your video files stay there. To plan an edit, Claude reads the
transcript, your notes and still pictures from the video through your own Claude account.

## What you need

- A Mac with Apple silicon (M1 or newer) and macOS 13.5 or newer
- The Claude app
- About 2 GB of free space and an internet connection for the one-time setup

## The five things you can say

| Say | What happens |
|---|---|
| "Set up the editor" | One time. Downloads what the editor needs (about 700 MB, usually 3 to 8 minutes). No password. |
| "Check my setup" | Tests each piece and says, in one sentence each, what is wrong and what to do. |
| "Open the editor" | Opens the page with your videos. It keeps running when Claude is closed. |
| "Update the editor" | Looks for a newer version, installs it, and brings this Mac in line. One step. |
| "Remove the editor" | Takes the editor's tools and settings off this Mac. Your videos stay. |

## Keep it in your Dock

Say "open the editor" once, then save the page as an app. It opens with one click, even when Claude is closed.

- **Google Chrome:** the three dots at the top right, then Cast, save, and share, then Install Cutting Room. (Some versions say Install page as app.) Then hold Control and click the new icon in your Dock, and choose Options, Keep in Dock.
- **Safari** (macOS Sonoma or newer): in the menu bar, File, then Add to Dock.

The page has the same steps, in its Guide under "Keep it in your Dock".

## Where things live

- Your videos and edits: `Movies > Edits` in your home folder.
- The editor's own tools and your settings: one folder, `.cutroom`, in your home folder. Remove deletes it.
- One small file that lets macOS keep the page running: `Library/LaunchAgents/com.cutroom.page.plist`. Remove deletes it too.

## What it changes for Claude on this Mac

Nothing of yours. If the Mac already has Python, Node or ffmpeg, yours stay in charge of all your other work; the editor uses
its own copies only for editing. If the Mac has none, Claude borrows the editor's, which also stops macOS offering to install
"developer tools". Removing the editor undoes this completely.

Third-party software the editor uses is listed in THIRD-PARTY.md.
