# Writing and pacing rules

## Bullets (right panel: *what to do*)

- Two to four per step, at most 12 words each.
- Start with the action verb: *Open*, *Click*, *Type*, *Choose*, *Wait*, *Check*.
- Quote UI labels exactly as they appear, in single quotes: `Click '+ New report'`.
- Never describe what is plainly visible ("a form appears"); say what the viewer does next.
- Put a user's caveat on the step it applies to ("Verify the numbers; the assistant is in beta"), not on a card nobody will remember.
- Fix transcript errors (misheard product names, wrong labels), but keep every claim the presenter made; do not add claims.
- Anchor each bullet to the moment its action happens in the footage: `("Click 'Generate'", 30.2)`. Omit the time only when the step is a single, even flow.
- A step that continues across scenes keeps its number and title; the panel keeps adding bullets. A new number resets the panel.

## Narration (`vo`: *why* or *what it means*)

- One or two short sentences per scene, second person, present tense.
- Explains the outcome or the meaning ("Regions below target are flagged in red"), never repeats the bullet ("Now click Generate").
- Spell out anything the voice would misread, then map it back for the captions with `SPOKEN_TO_WRITTEN`: form numbers letter by letter ("C G 22" → "CG 22"), addresses as "support at example dot com" → "support@example.com".
- User-dictated CTA and contact lines go in verbatim.
- Nothing confidential: the text goes to Microsoft. A caveat that must not be spoken goes in a bullet or a note card instead.
- Ava at +15 % speaks about 2.8 words per second: a 25-word line lasts about 9 s and wants about 3 bullets' worth of footage.

## Structure

title → value (three numbered benefits) → optional note (beta/scope caveat) → numbered steps → section card between use cases (`done` names what was just finished) → recap (one item per step or use case, three fit comfortably) → outro (headline, subtitle, CTA, contact).

## Annotations (left side)

- One spotlight per idea; label of 2-6 words; `t` covers the moment the viewer should look there, typically 1-4 s.
- Zoom 1.3-1.6× for forms, dialogs and chat input; 1.0 for whole-page context. Keyframes ease in over 0.9 s ending at `t`. Return to 1.0 before a layout shift.
- Click ripples on every meaningful click, at the pixel the cursor is on in the master.
- Never cut a wait entirely: mark it `fast=True` with a single "Wait while ..." bullet so the badge explains the speed-up.
- Show the prompt card (`prompt=("typed text", t0, t1)`) whenever the presenter types a request; the text reveals over t0..t1.
- Skip detours: cookie banners, unrelated tabs, notifications, the presenter looking for a file. Start the clip after them.
- Everything on the left is drawn at 67 % scale, so labels, badges and the prompt card are drawn larger than the UI; keep labels short.

## Pacing maths (what `render.py --estimate` does)

- Bullet reading time: `max(bullet_min, words / read_wps + bullet_pad)` (defaults 1.8 s, 3.5 wps, 0.6 s).
- Between anchors the clip plays as fast as needed to fit the reading time, up to `max_speed` (default 3.0); a badge "Sped up N×" appears from 1.2×.
- If reading time exceeds the footage, it plays at 1× and holds the last frame.
- Cards last `max(card_min, words / card_wps + 1 s)` and at least 2 s after their last element appears (defaults 3.5 s, 4.5 wps).
- Each scene lasts as long as its narration or its reading time, whichever is longer; "narration-bound" in the estimate means the voice is the longer one.
- Target length: 25-35 % of the raw demo unless the user asked otherwise. To shorten: tighten narration → shorten bullets → `RATE` up to about +20 % → `max_speed` up to 3 → cut a step only with the user's OK.

## Mapping coordinates

Contact sheets are 3×3 tiles of 640×360 at a fixed interval, timestamps burned in. Master pixel from a tile pixel: `x = (tile_x - col*640) * 3`, `y = (tile_y - row*360) * 3`. For finer placement use `render.py --preview <id>` and read positions off the still.
