# Phase 2e: effect pack (Oct 27 2026)

Moved here word for word from `SKILL.md` on December 17, 2026, so that an edit which does not use this does not load it. `SKILL.md` keeps the heading and a pointer.

Eight more looks, all built on the same two primitives (Chrome-rendered overlay PNGs; the Apple Vision person mask). Demo on the Humble reel: `shortform-edit/CANON_0001C004/plans/effects-demo.json` -> `out/effects-demo.mp4`; generic example `plans/example-effects.json`.

Overlay types (plan key `overlays`, same timing keys as 2c; `behind: true` puts any of them under the speaker):
- `ticklist`: sticky-note checklist; `items` tick in one per `tickEvery` frames (default 6) with the latest one highlighted in the brand colour; `sub` = small mono header, `title` optional. Default w 440 at x 0.22 / y 0.3, rotate -3. Sound: tick.
- `magazine`: full-frame cover chrome: `title` = masthead (Anton/Impact 250 px, `mastSize`/`mastTop`), `items` = cover lines as `"kicker|line"` alternating left/right (`linesTop`, `lineGap`), `sub` = issue line, barcode, white border (`border` px). Put it `behind: true` so the head overlaps the masthead; `part: "masthead"|"lines"` splits it into a behind layer and a front layer when the cover lines must stay readable.
- `newswall`: a wall of headline clippings, `items` = `{headline, source, date}` (or strings), popping in `stagger` frames apart on 12 preset `spots` (fractions + rotation; override per plan), `cardW` 360. Best `behind: true`.
- `glass`: frosted-glass text chip. Chrome renders the panel AND a solid panel-alpha mask; assemble.py blurs the video under the panel (`gblur` 16, timeline-enabled) through a full-length alpha track, then lays the panel on top. Over a dark backdrop the frosting is subtle by design.
- Animation on ANY free overlay: `anim.in: "orbit"` (swings in around its vertical axis with perspective; `"out": "orbit"` too), `anim.spin: true` + `spinFrames` (one full turn per N frames) for a continuously turning card/image.

Treatments (plan key `treatments`, each `{type, at|on_word(+after,offset), dur, ...}`; they always sit at the bottom of the behind stack):
- `paper`: the speaker as a paper cutout: `bg` (a colour `"#EAC11E"` or an image/video file) behind, a white edge ring (`edge` px, default 14: dilated silhouette) and a soft offset shadow (`shadow: false` to drop it) under the person. The mask is smeared to the frame border first (`fillborders`) or the ring draws a bar where the body exits the frame.
- `greenscreen`: `bg` colour / image / video (`src_start` for video) replaces the background for the window; the person comes through the mask with a fade in/out (`in`/`out` anim names).
- `dolly`: fake Vertigo. The background is a second piece of the same source rendered with a zoom ramp (`zoom_to` x the segment's zoom over the whole window) placed under the speaker, who stays at the base framing. The zoomed frame still contains the speaker, larger: that region (its own Vision mask, dilated) is filled with the UNZOOMED frame, which is background around the real silhouette, so there is no ghost and no smear. The window must sit inside one segment (it is shortened to the cut with a WARN). Keep `zoom_to` 1.15 to 1.3; past that the filled ring reads as a frozen patch on busy backdrops.
Cost: treatments need masks for their window (cached per source frame + geometry); a dolly adds one ramped piece (cached) and masks for it.
