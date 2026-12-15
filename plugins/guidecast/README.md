# guidecast plugin

A Claude Code plugin that packages the **GuideCast** skill: turn a demo recording (Teams/Zoom `.mp4`/`.mov`/`.mkv`/`.webm`) plus its `.vtt` transcript into a 1920×1080 split-screen instruction video (English or Hindi) with synced step bullets, cards, an optional locally composed music bed and a voiceover.

Only the narration text you approve leaves the machine, sent to Microsoft's speech service for the realistic voice; an offline macOS voice (`say`) is available as well.

## Install

From the GuideCast repository on GitHub, on any Mac with Claude Code:

```
/plugin install guidecast --marketplace vaibhav120895/Guide_Cast
```

or from a terminal:

```
claude plugin marketplace add vaibhav120895/Guide_Cast
claude plugin install guidecast@guidecast
```

Update later with `claude plugin update guidecast`. Alternatively copy `skills/guidecast/` to `~/.claude/skills/guidecast/`.

## Use

In Claude Code: "Use the guidecast skill to make a split-screen instruction video with voiceover from `demo.mp4` and `demo.vtt`." See `skills/guidecast/GETTING_STARTED.md` for the paste-ready first prompt and what to expect, and `skills/guidecast/README.md` for the security model and maintenance.

## Requirements

macOS only (setup stops on any other OS), Python 3.11+, optionally ffmpeg 7.1+ on PATH (a bundled copy is installed otherwise). No admin rights; packages are installed into per-session folders only, hash-locked.

## Layout

```
.claude-plugin/plugin.json
README.md
skills/guidecast/            the skill (SKILL.md, scripts/, reference/, templates/, docs)
```
