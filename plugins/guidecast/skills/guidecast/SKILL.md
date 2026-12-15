---
name: guidecast
description: Turn a raw screen or meeting recording of a software demo (Teams/Zoom .mp4/.mov/.mkv/.webm) plus its .vtt transcript into a split-screen instruction video in English or Hindi, with the annotated footage on the left, step bullets appearing in sync on the right, title/value/recap/outro cards, and a natural voiceover. Use for anything like "split-screen guide with voiceover", "narrated step-by-step beside a demo", "voiced instruction video", "turn this demo recording into a how-to video", or "make a training video from this screen recording". Only the narration text you approve leaves the machine, sent to Microsoft's speech service for the realistic voice; an offline robotic Windows voice is available as well.
---

# GuideCast

Builds a 1920x1080, 30 fps instruction video from a demo recording and its transcript. macOS build: the offline voice is the built-in `say` command (`say:Samantha`); the realistic voice is `edge:en-US-AvaNeural` through Microsoft's Edge read-aloud endpoint (`speech.platform.bing.com`). **Say this plainly to the user before the first send: only the approved narration text and the caller's IP go to Microsoft; nothing else ever does.** The offline voice sends nothing.

Hindi is supported end to end (narration, bullets, cards, captions): set `LANG = "hi"` in the scene file; the offline voice is `say:Lekha`, the realistic voice `edge:hi-IN-SwaraNeural` (female) or `edge:hi-IN-MadhurNeural` (male). Hindi on-screen text is shaped by the bundled ffmpeg (HarfBuzz) in Kohinoor Devanagari; see `reference/brand-defaults.md`.

Scripts live in `scripts/`; writing rules in `reference/demo-patterns.md`; brand roles in `reference/brand-defaults.md`; a worked scene file in `templates/scenes.example.py`. Read `reference/demo-patterns.md` before drafting bullets.

## Conventions

- `SKILL_DIR` = this folder. `SCRATCH` = the session scratchpad. `PYLIB=$SCRATCH/pylib`, `VOICELIB=$SCRATCH/pylib-voice`, `WORK=$SCRATCH/work`.
- Every Python call: `PYTHONPATH="$PYLIB" python3 "$SKILL_DIR/scripts/<script>.py" ...` (Python 3.11+; `setup.sh` prints the exact interpreter it chose, use that one).
- Long runs (full render, mux with music) go to the background with stdout and stderr redirected to files, then read those files. Never `2>/dev/null`: it hides failures.
- Times in the scene file are seconds in the **original recording**; pixels are in the 1920x1080 master. Contact-sheet tile pixel to master pixel: `x = (tile_x - col*640)*3`, `y = (tile_y - row*360)*3`.
- Keep the scene file and every output version (v1, v2, ...) in the user's folder: the scratchpad is temporary.

## Workflow

1. **New video: reply first with a checklist**, asking only for what you cannot already find. Paste-ready template:

   ```
   Recording path:
   Transcript (.vtt) path:
   Feature name:
   Extra notes (what to emphasise, what to skip, caveats):
   Ending: CTA line + contact line (default: "Try FEATURE today in PRODUCT, or reach out to us at CONTACT to learn more.")
   Target length: (default 25-35 % of the raw demo)
   Music: generate (original ambient bed, composed locally) / path to a licensed file / none
   Language: English (default) / Hindi
   Voice: English: Ava (realistic; the approved narration text is sent to Microsoft) / Samantha (offline macOS voice, nothing sent)
          Hindi:   Swara or Madhur (realistic, sent to Microsoft) / Lekha (offline macOS voice, nothing sent)
   ```

2. **Get the user's OK, then set up**: `bash "$SKILL_DIR/scripts/setup.sh" --pylib "$PYLIB" --voice "$VOICELIB"` (drop `--voice` if offline only). It installs hash-locked packages into those folders only, prints the ffmpeg it found, and says whether Roboto is installed. Ask before installing anything.

3. **Probe and crop**: `prep.py <recording> "$WORK" --probe`, look at `work/probe.jpg`, choose a 16:9 crop around the demo content (drop window chrome, side panels, the meeting gallery), then `prep.py <recording> "$WORK" --crop W:H:X:Y`. Look at every `work/sheet-NN.jpg`.

4. **Map the demo** from the contact sheets and the transcript: step ranges, click targets, the moments to anchor bullets on, layout shifts (new page, dialog, zoomed form), detours to skip (cookie banners, unrelated tabs), waits to speed up.

5. **Draft bullets and narration per step and show them to the user for approval before anything else.** Follow `reference/demo-patterns.md`: bullets say *what to do* with exact UI labels; narration says *why* or *what it means*; neither reads the other aloud.

   **Hindi**: write bullets, cards and narration in Devanagari (not romanised Hindi: the voices mispronounce it). Keep product names and the UI labels exactly as they appear on screen (`'Export PDF' पर क्लिक करें`); everyday loanwords stay in Devanagari (रिपोर्ट, क्लिक, बटन). Spell spoken email addresses the way they should be read (`reporting at acme dot test`) and map them in `SPOKEN_TO_WRITTEN`. Set `LANG = "hi"`; the Hindi defaults are `VOICE = "edge:hi-IN-SwaraNeural"`, `RATE = "+0%"`, `read_wps = 3.0`, `card_wps = 4.0`. Start from `templates/scenes.hindi.example.py`.

6. **Write the scene file** from `templates/scenes.example.py` (structure: title, value, optional note, numbered steps, section card between use cases, recap, outro). Save it beside the deliverables.

7. **Prepare the narration**: `tts.py <scenes.py> "$WORK" --prepare`. **Show every line of `work/vo/outbound.txt` and every scanner warning verbatim**, then ask exactly:

   > OK to send this text to Microsoft's speech service?

   Any edit to any `vo` means a new `--prepare` and a new approval. (Offline voice: skip the question; run `tts.py <scenes.py> "$WORK"`.) For Hindi the outbound text is Devanagari; show it as is and tell the user to read it before approving.

8. **After explicit approval**: `tts.py <scenes.py> "$WORK" --approved <sha256> --voice-lib "$VOICELIB"`. Report the self-test results it prints (six probes, all `blocked`) and the worker's environment. If Microsoft is unreachable, say so and offer the offline voice (`VOICE = "say:Samantha"`, Hindi: `"say:Lekha"`); never switch silently.

9. **Estimate**: `render.py "$WORK" <scenes.py> --estimate`. If over the target length, fix in this order: tighten narration, shorten bullets, raise `RATE` up to about +20 %, raise `PACE["max_speed"]` up to 3, cut a step only with the user's OK. Narration edits go back to step 7.

10. **Preview and render**: `render.py "$WORK" <scenes.py> --preview s1 s3 recap ...`, look at `work/preview/*.png`, fix layout (labels off-screen, bullets too long, wrong zoom). Then the full render in the background:

    ```
    PYTHONPATH="$PYLIB" nohup python3 "$SKILL_DIR/scripts/render.py" "$WORK" <scenes.py> > "$WORK/render.log" 2> "$WORK/render.err" &
    ```

    Read `render.log` for progress; `render.err` must be empty. Rendering runs at roughly 1-5 s per second of video.

11. **Mux**: `mux.py "$WORK" "<user folder>/<Name>.mp4" --check 5,40,90 [--music generate]`. Look at the check frames. It writes the web copy (`<Name>-web.mp4`, under 14 MB) and copies `captions.vtt`, `steps.vtt`, `instructions.md` beside the MP4. Copy `work/vo/sent_log.jsonl` to `<user folder>/vo/sent_log.jsonl`.

12. **Report**: file links, runtime, voice used, what was sent (line count, character count, SHA-256 from `sent_log.jsonl`), the self-test result, and say plainly that you could not listen to the audio.

## Revisions

- Bullets, callouts, zooms and cards: edit the scene file freely, re-run `--preview`, re-render.
- Narration: edit `vo`, run `--prepare`, show the new text, get a new approval, then `--approved <sha> --voice-lib ... <changed ids>` re-synthesises only those scenes.
- Keep earlier deliverables as `<Name>-v1.mp4`, `-v2`, ... and keep the scene file beside them.

## Troubleshooting

- `ffmpeg` missing: `setup.sh` installs `imageio-ffmpeg`, whose bundled binary is used when none is on PATH.
- `SceneFileError file:line`: the scene file is data only (strings, numbers, tuples, lists, dicts, `dict(k=v)`, earlier names). No imports, calls, arithmetic or f-strings.
- A spotlight label is cut off: move the rect or shorten the label (2-6 words).
- "narration-bound" in the estimate: the footage holds its last frame while the voice finishes; tighten that `vo` or add a bullet.
- Hindi letters look wrong in a preview (a vowel sign on the wrong side, a conjunct split): the text went through Pillow instead of ffmpeg. `common.ffmpeg()` must find an ffmpeg built with libharfbuzz (the imageio bundle is); `work/_text/` holds the rendered masks and can be deleted to force a re-render.
- Hindi text shows as boxes: Kohinoor Devanagari / Devanagari MT are missing (unusual on macOS); point `BRAND["fonts"]` at any Devanagari .ttf/.ttc.
