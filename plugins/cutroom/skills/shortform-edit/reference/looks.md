# Looks and side panels (wide and tall videos)

A look is a ready-made set of colors, paper, faces, cards and captions. `python3 scripts/looks.py` lists what there is: the person's own first, then the four that come with the kit (`handmade`, `night-grid`, `daylight`, `bold`).

## When
- The style or project this video follows names a look: use that one, by the id it gives you.
- The person asks for one by name or describes it ("the brown paper one" is `handmade`).
- Otherwise none. Do not choose a look for somebody who did not ask.

## How
Put it at the top of the plan: `"look": "handmade"`. It sets, under anything the plan itself says:
- `titlecard` overlays: their look, ground, faces and colors (`reference/titlecards.md` for what a card needs)
- `sidepanel` overlays: paper, ink, accent, strike-out and note colors, faces
- captions: face and color (not when the plan uses a caption `preset`)

Do not copy its colors or fonts into the plan. If one thing must differ in this video, set only that (`"style": {"strike": "#0A7D4F"}` on the overlay).

## Side panel (`sidepanel`, wide videos only)
Half the frame turns to paper and the speaker glides over into the other half. Points land as they are said, and can be struck out when they are dealt with.

```json
{"type": "sidepanel", "side": "right", "on_word": "reason", "dur": 24,
 "kicker": "Five reasons", "title": ["What stops you"], "hl": ["stops you"], "numbered": true,
 "items": [{"text": "I have to set up every time.", "on_word": "set up every time", "strike_on_word": "module one", "tag": "Module 1"},
           {"text": "Editing takes forever.", "on_word": "editing takes"}],
 "note": {"text": ["Pick one."], "label": "Your move", "on_word": "pick"}}
```
- `on_word` on the panel is one word. On a point, a strike or the note it can be a phrase, matched in order from the start of the panel; or give `at` / `strike_at` in edited seconds. A point with neither comes in with the panel.
- Start the panel about half a second before the first point is said (`"offset": -0.5`), and end it about a second after the last thing on it has been read.
- 2 to 6 points, each the speaker's own words cut to about 8 words. One idea per panel. The type shrinks to fit; a line saying the words do not fit means use fewer words.
- `side`: the side the speaker is NOT looking or gesturing towards. Keep one side for the whole video unless there is a reason.
- Strike a point out only when the speaker says it is wrong, solved or gone.
- `note` is a taped note in the handwriting face: one thing to do or remember, at most one per panel.
- Two panels that touch on the same side read as one: the speaker stays put and the words change.
- Captions are hidden while a panel is up (`"captions": true` keeps them). The caption file always has every word.
- Use it where a list, steps or a comparison is being said. A teaching video of 3 to 10 minutes takes 2 to 5 panels; a story takes none. Leave at least 8 seconds of the plain picture between panels.

## Check
Read every WARN from the render: a word that was not found, a point landing while the panel is down, words that do not fit. Then look at a still from the middle of each panel, one while the speaker is moving over, and one right after it leaves. The eyes should sit in the middle of the free half.
