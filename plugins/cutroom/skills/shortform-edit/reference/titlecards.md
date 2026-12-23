# Opening and closing cards (wide videos)

Added Dec 22 2026. A whole video (16:9: a course lesson, a YouTube video) can open on a title card and end on a closing card. The opening card builds on over the speaker's first frame, holds, then leaves to show them as they start talking. The closing card builds on over their last frame and stays to the end. Cards are for wide videos only; on a tall video the engine leaves them out with a warning.

## When to add them

Only when one of these is true:

- the person asks for an opening card, a title card, an intro card, a closing card or an "up next" card;
- the style or brand sheet this video follows says its videos have them;
- `config.json` has a `titlecards` block with `"always": "wide"` and this is a wide video.

Never add one on your own to a video that did not ask for it. When a card is asked for and you do not have its wording, write it from the transcript (see Wording), then file ONE question with `notes.py ask` naming the lines you wrote, so the person can correct them.

## The plan

Two plan keys hold the frame the cards sit on, and one overlay each draws them:

```json
"head": 4.5,
"tail": 4.0,
"overlays": [
  {"type": "titlecard", "role": "open",  "tag": "Module 1 · Film · Lesson 02", "title": ["Build a studio", "that's always", "ready."], "hl": ["always", "ready."], "excuse": "“I have to set everything up every time I film.”"},
  {"type": "titlecard", "role": "close", "tag": "Up next · Lesson 03", "title": ["Light, sound,", "framing."], "hl": ["framing."], "move": ["Pick your one spot.", "Leave it set up."]}
]
```

- `"head"`: seconds the FIRST frame is held, silent, before the talk. 4.5 suits a card with a title and one more line; 3.5 a title alone. Every edited time in the plan and in the printed dry run counts from the start of the hold, so the first word of a plan with `"head": 4.5` is at about 4.6 s. Nothing else in the plan needs changing: anchors on words (`on_word`, `after_src`, `at_src`) move by themselves. A fixed `"at"` on another overlay, on b-roll or in `split` is an edited time, so add the hold to it when you add `head` to a plan that already had one.
- `"tail"`: seconds the LAST frame is held (it was already there for end cards). 4 suits a closing card.
- An opening card needs `head` and a closing card needs `tail`; the dry run warns when one is missing, because the card would cover the talk.
- Leave `at` and `dur` off. The opening card starts at 0 and lasts the hold plus 0.45 s (it finishes leaving just after the talk starts); the closing card fills the tail. Captions are off while a card is up, and the face check ignores it.
- `"sfx": "<name>"` on a card plays one sound from the sound set as it builds. The default is silence.

### What a card can say

| Key | What it is | Notes |
|---|---|---|
| `tag` | the small label in the tab | "Lesson 02", "Module 1 · Film · Lesson 02", "Up next · Lesson 03", "Welcome" |
| `course` | the course or series name under the tab | usually set once in `config.json` |
| `title` | the title, ONE STRING PER LINE | you break the lines; see Fit |
| `hl` | the phrase or phrases that get the highlight | each must sit inside one line of the title, spelled the same |
| `excuse` | one line that is struck out after it lands (opening card) | the objection, myth or old way this video answers, in quotes |
| `move` | one or two short lines (closing card) | the one thing to do before the next video |
| `move_label` | the small label over `move` | default "Your move before then" |
| `photo` | a cutout PNG of the person (see Photo) | optional; with it the title has less width |
| `look` | `"plain"` or `"paper"` | default `plain` |

### The two looks

- **`plain`**: dark ground, a bar and the tag in the brand colour, the title in the brand's second font (`brand.font2`), the highlighted phrase underlined in the brand colour. No photo unless one is given.
- **`paper`**: handmade. Cream paper, a black tab, the course name and the small lines in a handwriting face, the title in a marker face with a highlighter swipe, the excuse struck out in red, the photo as a paper cutout with a strip of tape, and on a closing card the move on a taped sticky note. The marker face is the FILE in `style.title_file`, else `brand.card_font` (also a file path), else the handwriting face. The handwriting face is `style.hand` (the name of an installed font) or `style.hand_file`, else `brand.font`.

### Defaults in `config.json`

Anything a person uses on every card goes in the settings once, and a plan's own keys win over it:

```json
"titlecards": {
  "look": "paper",
  "course": "My Course",
  "photo": "~/Movies/Edits/Library/Photos/me-cutout.png",
  "always": "",
  "style": {"title_file": "~/Library/Fonts/MyMarker-Regular.ttf", "hand": "My Handwriting"}
}
```

With that block a plan's card needs only `role`, `tag`, `title`, `hl` and `excuse` or `move`. `style` also takes `paper_color`, `ink`, `soft`, `accent`, `strike`, `note`, `title_size`, `photo_h`, `photo_x`, `photo_y`, `photo_rot`, `tape` (false = no tape), and `paper` on the card itself can name a paper texture picture laid over the paper colour.

## Wording

- **Title:** the video's own title in the person's words, sentence case, a full stop if they write that way. Not a summary you invented. If the footage starts with a slate ("Lesson two, build a studio that's always ready"), that is the title.
- **Tag:** from the slate, the file name or the style's rule. Do not guess a lesson number: ask.
- **Excuse:** only when the style or the person asks for one. Use the objection as the person says it in the video when they do.
- **Move:** one action, said as an instruction, that the person names in the video ("pick your one spot and leave it set up"). If they name none, leave `move` off and say so in your question.
- Next-video titles on a closing card come from the person (the course outline, the style's rules, their note), never from a guess.

## Fit

The card is laid out on a 1920x1080 board and scaled to the video.

- `paper` look with a photo: about 14 characters a line at the default size (150), three lines at most. Without a photo: about 26.
- `plain` look: about 24 characters a line at 132, with or without a photo.
- A longer title: break it into more lines first; then lower `style.title_size` (120 is still strong); drop the photo last.
- The excuse fits one line up to about 50 characters with a photo; longer wraps to two.

## Photo

A paper cutout: the person cut out of a photo with a white, scissor-cut border. Make one from a clean, well-lit photo (no props in front of them, cropped no tighter than the waist):

```bash
python3 scripts/paper_cutout.py photo.jpg me-cutout.png --edge 30 --paper "#FFFFFF" --max 2000
```

Keep it on the library's Photos shelf and name it in `config.json` `titlecards.photo`. The card shows the top of it and lets the rest run off the bottom of the frame, so a waist-up or thigh-up photo both work.

## Check before delivering

- Dry run: no `WARN`, and the two `overlay N titlecard` lines show the times you expect.
- Stills: one about a second before the end of the hold (the whole opening card, nothing cut off at the right edge of the title, the highlight on the right words), one a second after the talk starts (the card is gone), one near the very end (the whole closing card).
- Read every word on both cards against the transcript and the person's wording. A typo on a title card is the first thing they see.
- The first caption appears after the card has left.
