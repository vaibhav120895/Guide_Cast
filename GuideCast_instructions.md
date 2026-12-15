# GuideCast: how to use the skill

GuideCast turns a screen or meeting recording of a software demo, plus its transcript, into a split-screen instruction video: the annotated footage on the left, numbered step bullets appearing in sync on the right, title/value/recap/outro cards, an optional music bed, and a spoken narration in English or Hindi.

The skill is installed at `~/.claude/skills/guidecast`, so it works in any Claude Code session on this Mac. The source lives in this project under `plugins/guidecast/`. The full walkthrough shipped with the skill is [GETTING_STARTED.md](plugins/guidecast/skills/guidecast/GETTING_STARTED.md).

## Installing on another Mac

This project is a Claude Code plugin marketplace (manifest in `.claude-plugin/marketplace.json`). Once it is pushed to GitHub, install the skill on any Mac with Claude Code in one step, replacing `<owner>/<repo>` with the GitHub repository:

```
/plugin install guidecast --marketplace <owner>/<repo>
```

or from a terminal:

```
claude plugin marketplace add <owner>/<repo>
claude plugin install guidecast@guidecast
```

The plugin is installed at user scope, so it is available in every project and session on that machine. Update it later with `claude plugin update guidecast`. If a machine also has a copy in `~/.claude/skills/guidecast`, delete that copy so the skill is not listed twice.

The skill needs macOS (the offline voice uses the built-in `say` command) and local access to the recording, so it is not usable from claude.ai chat on phone or web.

## 1. Gather two files

- **The recording**: a local `.mp4`, `.mov`, `.mkv` or `.webm` (Teams and Zoom exports work).
- **The transcript**: the `.vtt` file from the same meeting.

Nothing needs admin rights. A bundled ffmpeg is used if none is installed, and the Python packages go into the session's scratch folder only.

## 2. Start a new Claude Code session and paste a prompt like this

Fill in the blanks:

```
Use the guidecast skill to make a split-screen instruction video with voiceover.
Recording: /path/to/demo.mp4
Transcript: /path/to/demo.vtt
Feature name: <feature>
Notes: <what to emphasise, what to skip, caveats such as beta or licence>
Ending: Try <feature> today in <product>, or reach out to us at <contact> to learn more.
Target length: about 30 % of the raw demo
Music: generate
Language: English
Voice: Ava
```

For a **Hindi** video set `Language: Hindi` and `Voice: Swara` (female) or `Voice: Madhur` (male). Everything on screen, the captions and the narration then come out in Hindi (Devanagari). Product names and UI labels stay as they appear on screen.

## 3. Pick the voice knowingly

| Voice | Language | Where it runs | What leaves the machine |
|---|---|---|---|
| Ava | English | Microsoft's speech service | Only the narration lines you approve |
| Swara, Madhur | Hindi | Microsoft's speech service | Only the narration lines you approve |
| Samantha | English | Built-in macOS voice | Nothing |
| Lekha | Hindi | Built-in macOS voice | Nothing |

The realistic voices sound natural; the offline voices are more robotic. If the narration would mention anything confidential, choose the offline voice or move that detail into a bullet (bullets are never sent anywhere).

## 4. Approve as you go

Claude will:

1. Ask for anything missing from the checklist, then ask before installing the two small package sets.
2. Probe the recording, choose the crop, and map the demo from contact sheets plus the transcript.
3. **Show you the step bullets and the narration for approval.** Check the UI labels against the real screen and edit anything you like.
4. **Show the exact narration text and ask: "OK to send this text to Microsoft's speech service?"** Nothing is sent until you say yes. For Hindi, the text is shown in Devanagari; read it before approving. Any later edit to the narration repeats this question for the changed lines only.
5. Render (a few minutes for a long demo), mix the audio and show you check frames.

## 5. Collect the output

In the folder you named:

- `<Name>.mp4`: the full-quality video.
- `<Name>-web.mp4`: a copy under 14 MB for uploads and chat.
- `captions.vtt`: the narration as captions.
- `steps.vtt`: the step bullets with timings.
- `instructions.md`: the written step-by-step guide.
- `scenes.py`: the scene file that produced the video.
- `vo/sent_log.jsonl`: the audit record of what was sent for the voice (voice, hash, character count, resolved addresses, self-test result).

## 6. Play the video once yourself

Claude cannot hear the audio and will say so in its report. Listen through the narration before you share the video.

## Changing things afterwards

Tell Claude in plain words what to change:

- "Step 3 bullet 2 should say 'Choose All regions'."
- "Zoom in on the dropdown in step 4."
- "The recap should list four items."
- "Make the outro say ..."

Bullets, callouts, zooms and cards change without a new approval. Narration edits come back to you for approval before only the changed lines are re-voiced. Earlier versions are kept as `<Name>-v1.mp4`, `-v2`, and so on, with the scene file beside them.

## Hand-editing the scene file

If you prefer to edit the scene file directly, start from one of the templates:

- [scenes.example.py](plugins/guidecast/skills/guidecast/templates/scenes.example.py) (English)
- [scenes.hindi.example.py](plugins/guidecast/skills/guidecast/templates/scenes.hindi.example.py) (Hindi)

Brand colours, fonts and layout roles are documented in [brand-defaults.md](plugins/guidecast/skills/guidecast/reference/brand-defaults.md); the writing rules for bullets and narration are in [demo-patterns.md](plugins/guidecast/skills/guidecast/reference/demo-patterns.md).

## Worked examples

Finished output from the test runs is in [test-output/](test-output/) (English) and [test-output/hindi/](test-output/hindi/) (Hindi, both the Swara and the offline Lekha versions).
