# GuideCast — getting started

GuideCast makes a split-screen instruction video from a screen or meeting recording of a software demo: the demo footage on the left with zooms and callouts, numbered step bullets on the right that appear as the presenter does each thing, title/benefit/recap/closing cards, a calm music bed if you want one, and a spoken narration.

## What you need

- **The recording**: a local `.mp4`, `.mov`, `.mkv` or `.webm` (Teams and Zoom exports work).
- **The transcript**: the `.vtt` file from the same meeting.
- **A Mac** with Python 3.11 or newer (`python3 --version`). The skill does not run on Linux or Windows, and setup says so plainly if you try. ffmpeg is optional: a bundled copy is installed if none is found. Nothing is installed system-wide and no admin password is needed.
- About 10 minutes for a 15-minute demo: most of it is you reading and approving the text.

## About the voice (read this)

Two voices are available:

- **Ava** (realistic): the narration lines you approve are sent to Microsoft's speech service and come back as audio. Only those lines go, nothing else from your machine, and you see the exact text and approve it first. If the lines mention anything confidential, choose the offline voice instead, or move that detail into a bullet.
- **Samantha** (offline, the macOS built-in voice): nothing leaves your machine. The voice sounds more robotic.

For a **Hindi** video say so in the first message: everything on screen and the narration will be in Hindi. The voices are **Swara** or **Madhur** (realistic, sent to Microsoft the same way as Ava) and **Lekha** (offline). You will be shown the Hindi narration before it is sent; read it first.

## First prompt

Paste this into Claude Code (fill in the blanks):

```
Use the guidecast skill to make a split-screen instruction video with voiceover.
Recording: /path/to/demo.mp4
Transcript: /path/to/demo.vtt
Feature name: <feature>
Notes: <what to emphasise, what to skip, caveats such as beta or licence>
Ending: Try <feature> today in <product>, or reach out to us at <contact> to learn more.
Target length: about 30 % of the raw demo
Music: generate
Voice: Ava
```

## What to expect

1. Claude asks for anything missing, then asks before installing the two small package sets.
2. It looks at the recording, picks the crop, and maps the demo from contact sheets and the transcript.
3. **It shows you the step bullets and the narration for approval.** Edit anything; exact UI labels matter.
4. **It shows you the exact narration text and asks: "OK to send this text to Microsoft's speech service?"** Nothing is sent until you say yes. Any later edit to the narration repeats this question for the changed lines.
5. It renders (a few minutes for a long demo), mixes the audio and shows you check frames.
6. You get, in your folder: `<Name>.mp4`, `<Name>-web.mp4` (under 14 MB for uploads), `captions.vtt` (narration), `steps.vtt` (bullets), `instructions.md` (the written guide), the scene file, and `vo/sent_log.jsonl` (what was sent for the voice).

Claude cannot listen to the audio; it will say so. Play the video once before you share it.

## Changing things afterwards

Tell Claude what to change: "step 3 bullet 2 should say 'Choose All regions'", "zoom in on the dropdown", "the recap should list four items", "make the outro say ...". Bullets, callouts and cards change freely; narration changes come back to you for approval before the changed lines are re-voiced. Earlier versions are kept as `-v1`, `-v2`, ...
