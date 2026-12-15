# Prompt: rebuild the GuideCast skill from scratch

Paste everything below the line into a fresh Claude Code session on the machine where you want the skill. It describes GuideCast completely enough for Claude to rebuild it: the files, the scripts and their command lines, the scene-file grammar, the rendering rules, the pacing maths, the security model and the workflow Claude follows when the skill runs. Replace the `<...>` placeholders first (brand colours, contact line, skill folder).

---

I want you to build a Claude Code skill called **guidecast** (folder `<~/.claude/skills/guidecast>`), then package it as a plugin (`plugins/guidecast/` with `.claude-plugin/plugin.json`, a `README.md`, and the skill copied under `skills/guidecast/`). Work in this order: ask me to approve the two package installs, build the scripts, test each against a short screen recording I will give you, then write the docs. Ask before installing anything.

## 1. What the skill does

GuideCast turns a raw screen or meeting recording of a software demo (Teams/Zoom `.mp4`, `.mov`, `.mkv`, `.webm`) plus its transcript (`.vtt`) into a **split-screen instruction video with a natural voiceover**:

- **Left 70 % of a 1920×1080 frame:** the cropped demo footage, annotated with zooms, spotlight callouts with short labels, gold click ripples, a "YOUR PROMPT" card while the presenter types, and a "Sped up N×" badge on waits.
- **Right 30 %:** a white instruction panel showing the step number, step title and two to four bullets that appear one at a time in sync with the footage. The newest bullet is highlighted, earlier bullets dim toward white. The panel resets when the step changes; consecutive scenes sharing the same step keep adding bullets.
- **Full-screen cards** between and around the steps: title, value (three numbered benefits), an optional self-contained "note" card for beta/scope caveats, section cards between use cases, a recap card, and an outro card with CTA and contact line.
- **A conversational voiceover** (`vo` per scene) that explains *why* or *what it means*, while the bullets say *what to do* with exact UI labels. Neither reads the other aloud.
- **Optional background music**, an original calm ambient track composed locally, ducked under the voice.
- **Outputs** into the user's folder: `<Name>.mp4`, a web copy under 14 MB, `captions.vtt` (narration), `steps.vtt` (bullets), `instructions.md` (the written step guide), and `vo/sent_log.jsonl` (the audit log of what was sent for the voice).

The default voice is `edge:en-US-AvaNeural` through **edge-tts** (Microsoft's Edge read-aloud endpoint, `speech.platform.bing.com`). That means the approved narration text and the caller's IP go to Microsoft and nothing else ever does. The offline fallback is a Windows voice, `winrt:Microsoft Mark` (or `sapi:Microsoft Zira Desktop`), which sends nothing. The skill must say this plainly to the user.

## 2. Files to create

```
guidecast/
  SKILL.md                     # the workflow Claude follows (section 7)
  README.md                    # for maintainers: security model, requirements, upgrading deps
  GETTING_STARTED.md           # for new users: prerequisites, the paste-ready first prompt, what to expect
  requirements.in / .txt       # Pillow + imageio-ffmpeg, hash-locked (section 6)
  requirements-voice.in / .txt # edge-tts + its dependencies, hash-locked, separate
  reference/demo-patterns.md   # writing and pacing rules (section 5)
  reference/brand-defaults.md  # palette, fonts, how to override in the scene file
  templates/scenes.example.py  # a complete worked example scene file
  scripts/
    setup.ps1       prep.py           render.py       mux.py     make_music.py
    tts.py          voice_sandbox.py  common.py       scenefile.py
    tts_winrt.ps1   tts_sapi.ps1      tts_voices.ps1
```

Target platform: Windows 10/11, Windows PowerShell 5.1, Python 3.11+ on PATH, ffmpeg 7.1+ (a system ffmpeg on PATH is preferred; the copy bundled in `imageio-ffmpeg` is the fallback). No admin rights, nothing installed system-wide: packages go into `--target` folders in the session scratchpad.

## 3. Script contracts

All scripts run with `PYTHONPATH=<scratch>\pylib`. Each one that uses ffmpeg prints which ffmpeg it found and its version, and warns below 7.1.

**`common.py`:** `ffmpeg()` (locate, print, version-check) and `local_video(path)` (accept only existing local .mp4/.mov/.mkv/.webm; reject anything else, including URLs).

**`setup.ps1 -PyLib <dir> [-Voice <dir>]`:** checks Python ≥ 3.11; `pip install --require-hashes --only-binary :all: --no-deps --target <PyLib> -r requirements.txt`; with `-Voice`, the same for `requirements-voice.txt` into a *different* folder (refuse if the two paths are equal); then imports `common` to report ffmpeg, and reports whether Roboto is installed. Stops on any checksum mismatch.

**`prep.py <recording> <work> --probe`** prints stream info and saves `work/probe.jpg` so Claude can decide the crop. **`prep.py <recording> <work> --crop W:H:X:Y`** writes `work/master.mp4` (the crop scaled to 1920×1080, original timeline kept) and contact sheets `work/sheet-NN.jpg` (3×3 tiles of 640×360 at a fixed interval, with timestamps burned in). Master pixel = (tile x − col·640)·3, (tile y − row·360)·3.

**`scenefile.py`:** `load(path)` parses the scene file **as data with `ast`, never `exec`**. Allowed at top level: comments, a docstring, `NAME = value`. Allowed values: strings, numbers, booleans, None, tuples, lists, `{}` dicts, `dict(k=v)` calls, negative numbers, and names assigned earlier in the file. Anything else (imports, other calls, attribute access, expressions, `**` unpacking) raises `SceneFileError` with file:line. Accept a UTF-8 BOM (`utf-8-sig`). Requires a `SCENES` list.

**`render.py <work> <scenes.py> --estimate`** prints per-scene and total runtime without rendering. `--preview id id ...` writes stills to `work/preview/`. `--guides` writes `instructions.md`, `steps.vtt`, `timeline.json` and the assembled voice track only. **No flag** renders the full video: frames drawn with Pillow and piped raw to ffmpeg's stdin as `-f rawvideo ... -i pipe:0` (not `-i -`: ffmpeg 7 maps `-` to its `fd` protocol, which the whitelist below rejects), encoding `work/render.mp4` (H.264, yuv420p, 30 fps). It also writes `captions.vtt` from the `vo` lines using `SPOKEN_TO_WRITTEN` to map spoken forms back to written ones. Rendering costs about 4–5 s per second of video, so the full render runs in the background.

**`tts.py`:**

- `tts.py <scenes.py> <work> --prepare` writes `work/vo/outbound.txt`, the **exact** text that would be sent, one line per scene with `vo` (whitespace collapsed), prints its SHA-256 and prints warnings from a sensitive-text scanner: email addresses, spoken emails or domains ("x at y dot com"), URLs and hostnames, long numbers (7+ digits with spaces or dashes), and words such as confidential, internal only, nda, password, secret, unreleased, roadmap, draft, do not share, proprietary, customer list. Nothing is sent.
- `tts.py <scenes.py> <work> --approved <sha256> --voice-lib <pylib-voice> [scene ids...]` refuses unless the hash matches `outbound.txt` *as it is now*, runs the sandbox self-test (below) and refuses if anything is not blocked, then sends the approved lines (or only the named scene ids) through the sandboxed worker, converts each returned MP3 to `work/vo/<id>.wav` with ffmpeg, writes `durations.json`, retries clips that come back truncated, and appends one JSON line per send to `work/vo/sent_log.jsonl` (time, voice, hash, scene ids, character count, any blocked attempts).
- `tts.py <scenes.py> <work> [scene ids...]` with an offline `VOICE` (`winrt:` or `sapi:`) synthesises locally through the PowerShell helpers; no approval needed. The helpers take all input through environment variables (never command-line text, never `-ExecutionPolicy Bypass`): `tts_winrt.ps1` uses `Windows.Media.SpeechSynthesis`, `tts_sapi.ps1` uses `System.Speech`, `tts_voices.ps1` lists both. `tts.py --list-voices` prints them.
- `RATE` must match `[+-]?\d{1,2}%`.

**`voice_sandbox.py <pylib-voice> <sandbox dir>`**, started only by `tts.py` as `python -I` (isolated mode), in an empty folder, with an environment of only `PATH`, `SystemRoot`, `TEMP`, `TMP`. The job arrives on stdin as JSON `{"voice","rate","lines":[{"id","text"}]}` or `{"selftest": true}`. It never receives project paths, the recording, the transcript or the scene file. Before importing edge-tts it installs:

- a `socket.getaddrinfo` wrapper that allows lookups only for `speech.platform.bing.com` on port 443 and records the resolved IPs;
- a `sys.addaudithook` hook: `open` for writing only under the sandbox dir, `open` for reading only under the Python install, `pylib-voice` and the sandbox dir; `socket.connect` only to the recorded IPs on 443, or to loopback ports the process itself bound (asyncio's socketpair on Windows); deny `subprocess.Popen`, `os.system`, `os.exec*`, `os.spawn*`, `os.startfile`, `os.posix_spawn`, `ctypes.dlopen`, `ctypes.dlsym`, `webbrowser.open`;
- `sys.dont_write_bytecode = True`, and `sys.path.insert(0, pylib-voice)` since `-I` ignores `PYTHONPATH`. Every denial raises `PermissionError`, is collected in a `blocked` list and reported back as JSON. The **self-test** attempts: read `%SystemRoot%\win.ini`, write a file outside the sandbox, look up `example.com`, connect to an arbitrary IP on 443, `subprocess.run`, `os.system`; each must report "blocked", and it returns the environment variable names. State in the docs that this is an in-process sandbox, not an OS one: it limits what this program does and cannot control what Microsoft does with the text.

**`mux.py <work> <output.mp4> [--music generate | --music <local .mp3/.wav/.m4a>] [--music-volume 0.25] [--seed 7] [--web-max-mb 14] [--check t1,t2,...]`:** joins `render.mp4` with the voice track (loudness-normalised); with music, mixes the bed with a sidechain duck under the voice (target about −25 dB in pauses, speech level unchanged); writes the deliverable, a web copy under the size cap, and check frames at the given seconds; copies `captions.vtt`, `steps.vtt`, `instructions.md` next to the MP4.

**`make_music.py <out.wav> --seconds N [--seed 7] [--key D]`:** composes an original calm ambient bed with the standard library only (`array`, `math`, `random`, `wave`) and ffmpeg: D major, progression Imaj7–vi7–IVmaj7–Vsus4, about 64 BPM, soft additive-synth pads with slow attack/release, a few partials, gentle stereo. Generation takes about real time. Reason: no licensed music exists on the machine and downloads are not wanted.

## 4. Scene-file grammar (`templates/scenes.example.py`)

Top-level names:

```python
PACE = dict(read_wps=3.5, bullet_min=1.8, bullet_pad=0.6, max_speed=3.0, card_wps=4.5, card_min=3.5, lead=0.8)
VOICE = "edge:en-US-AvaNeural"      # or "winrt:Microsoft Mark"
RATE = "+15%"
SPOKEN_TO_WRITTEN = {"C G 22": "CG 22", "support at example dot com": "support@example.com"}
BRAND = {}                          # override colours/fonts, see reference/brand-defaults.md
SCENES = [ ... ]
```

Each scene is a `dict(...)`. Times are seconds in the **original recording**; x/y/rects are pixels in the 1920×1080 master.

Clip scene: `dict(id="s1", kind="clip", src=(t0, t1), step=(n, "Title") or (n, "Title", "EYEBROW"), vo="...", bullets=[("text", anchor_time), ...], zoom=[(t, cx, cy, z), ...], spots=[dict(rect=(x0,y0,x1,y1), t=(t0,t1), label="2-6 words")], clicks=[((x,y), t)], prompt=("typed text", t0, t1), fast=True)`. A bullet appears when the footage reaches its anchor time (omit the time to space evenly). Zoom keyframes ease in over ≤ 0.9 s ending at `t`. Spots dim everything else, outline the rect and show the label. `fast=True` marks a wait: played as fast as the bullets allow with a "Sped up N×" badge.

Card scenes: `kind="card"` with `card` one of `title` (eyebrow, title, subtitle), `value` (eyebrow, headline, items=[(title, body)×3]), `note` (eyebrow, badge, headline, body), `section` (done, eyebrow, title, subtitle), `recap` (eyebrow, headline, items=[(eyebrow, title, body)...], card width derived from the item count so three fit), `outro` (headline, subtitle, cta, contact). Item appear times are automatic; every card may carry `vo`.

## 5. Writing and pacing rules (`reference/demo-patterns.md`)

- Bullets: two to four per step, ≤ 12 words, start with the action verb, quote UI labels exactly, never describe what is plainly visible, put a user's caveat on the step it applies to, fix transcript errors, keep every claim the presenter made, anchor each bullet to the moment its action happens.
- Narration: one or two short sentences per scene, second person, present tense, explains outcome or meaning, never repeats the bullet; spell out things the voice would misread (form numbers letter by letter, "at … dot com") and map them back with `SPOKEN_TO_WRITTEN`; user-dictated CTA/contact lines verbatim; nothing confidential, because it goes to Microsoft (a caveat that must not be spoken goes in a bullet or card instead).
- Structure: title → value → optional note → numbered steps → section card between use cases → recap → outro.
- Annotations: one spotlight per idea; zoom 1.3–1.6× for forms and chat, 1.0 for whole-page context; ripples on every meaningful click; never cut a wait entirely; show the prompt card when the presenter types; skip detours (cookie banners, unrelated tabs).
- Pacing maths: bullet reading time `max(bullet_min, words/read_wps + bullet_pad)`; clips play between anchors as fast as needed up to `max_speed`, and if reading time exceeds footage they play at 1× then hold the last frame; cards get `max(card_min, words/card_wps + 1 s)` and at least 2 s after their last element; each scene lasts as long as its narration or its reading time, whichever is longer; Ava at +15 % speaks about 2.8 words/s, so a 25-word line wants about 3 bullets. Everything on the left is drawn at 67 % scale, so labels and prompt cards are drawn larger.

## 6. Security model (document it in README.md and implement all of it)

- `requirements.txt` and `requirements-voice.txt` generated with `uv pip compile <file>.in --generate-hashes --universal --python-version 3.11`, installed with `--require-hashes --only-binary :all:`; run `pip-audit` on both; never hand-edit hashes. Main packages: Pillow and imageio-ffmpeg only. Voice packages: edge-tts and its dependencies, in their own folder that the main scripts never import.
- Every ffmpeg input uses `-protocol_whitelist file` (`pipe` for the renderer's stdin); only local video inputs are accepted.
- Scene files are parsed as data, never executed. Any text written into generated scripts or HTML is escaped.
- The voice path: approval gate (exact outbound text + SHA-256, re-approval on any edit), isolated worker, single-host network allow-list, read/write path allow-lists, no subprocesses or ctypes, self-test before every send, audit log of every send, offline voice as the fallback that is offered and never switched to silently.

## 7. The workflow in `SKILL.md`

The skill description (frontmatter) should trigger on anything like "split-screen guide with voiceover", "narrated step-by-step beside a demo", "voiced instruction video", and must end with this sentence: "Only the narration text you approve leaves the machine, sent to Microsoft's speech service for the realistic voice; an offline robotic Windows voice is available as well."

When invoked, Claude:

1. Treats it as a **new video** and replies first with a checklist asking for: recording path, transcript path, feature name, extra notes, ending (CTA and contact), target length (default 25–35 % of the raw demo), music (`generate`, a licensed local file, or none), and voice (Ava, which sends approved narration to Microsoft, or Mark, offline), with a paste-ready template. Asks only for what it can't already find.
2. Gets the user's OK, then runs `setup.ps1` (with `-Voice` unless offline only).
3. Runs `prep.py --probe`, chooses the crop, runs `prep.py --crop`.
4. Maps the demo from the contact sheets and transcript: step ranges, click targets, moments, layout shifts.
5. Drafts bullets and narration per step and **shows them to the user for approval before anything else**.
6. Writes the scene file from the template.
7. Runs `tts.py --prepare`, **shows every line of `outbound.txt` and every warning verbatim**, and asks exactly: "OK to send this text to Microsoft's speech service?" Any edit means a new `--prepare` and a new approval.
8. After explicit approval, runs `tts.py --approved <sha256> --voice-lib ...`, reports the self-test results. If Microsoft is unreachable, says so and offers the offline voice; never switches silently.
9. Runs `render.py --estimate`; if over the target length, fixes in this order: tighten narration, shorten bullets, raise `RATE` up to about +20 %, raise `max_speed` up to 3, cut a step only with the user's OK.
10. Previews a few scene ids, checks layout, then renders in the background (`Start-Process -Wait -RedirectStandardOutput/-RedirectStandardError`; never `2>$null`, it hides failures).
11. Muxes with `--check` frames (and `--music generate` if wanted), views the frames, copies the captions, steps and instructions beside the MP4.
12. Reports links, runtime, voice used, what was sent (line count, character count, hash from `sent_log.jsonl`), the self-test result, and says it could not listen to the audio.

Revisions: bullets, callouts and cards edit freely; narration edits need a new prepare and approval, then re-synthesise only the changed scene ids. Keep earlier versions as v1, v2, … and keep the scene file beside the deliverables, since the scratchpad is temporary.

## 8. Brand defaults (`reference/brand-defaults.md`)

Default palette roles, overridable through `BRAND["colors"]` and `BRAND["fonts"]` in the scene file: `dark` <#00358e> (title/outro backgrounds, labels, badges), `primary` <#0062ff> (spotlight ring, numbers, progress bar, section card), `text` <#03183c> (text and dimming only, never a fill block), `soft` <#edf4ff> (value and note cards, the left-side background), `white`, `click` <#ffc600> (ripples), `highlight` <#6eefff> (eyebrows on dark). Display font <Georgia>, body font <Roboto> with Arial fallback. Never draw or fake a logo; ask for an approved file.

## 9. Practical gotchas to build around

- PowerShell `Out-File` writes a BOM: loaders use `utf-8-sig`.
- Long Python/ffmpeg runs go through `Start-Process -Wait` with redirected output; never `2>$null`.
- The web copy must stay under 14 MB for canvas uploads.
- Default closing line placeholder: "<Try FEATURE today in PRODUCT, or reach out to us at CONTACT to learn more.>"

Build it, test the whole chain on my recording with the offline voice first, then with the sandboxed voice after I approve the outbound text, and show me the check frames.
