# GuideCast — maintainer notes

GuideCast turns a demo recording plus its `.vtt` transcript into a split-screen instruction video with synced step bullets, cards, an optional locally composed music bed and a voiceover. `SKILL.md` is the workflow Claude follows; this file covers the security model, requirements and how to upgrade dependencies.

## Requirements (macOS build)

- macOS only: `setup.sh` stops with exit code 3 on any other OS (`say`, the Kohinoor font and the voice sandbox are macOS-specific). macOS 12+ on Apple silicon or Intel; Python 3.11+ (`setup.sh` picks `python3.13`, `3.12`, `3.11` or `python3` in that order, or pass `--python`).
- ffmpeg 7.1+ on PATH is preferred; otherwise the binary bundled in `imageio-ffmpeg` is used (`common.ffmpeg()` prints which one and warns below 7.1). The bundle has no `ffprobe`; stream info then comes from ffmpeg's banner.
- Fonts: Georgia (display) and Roboto (body) are preferred; Arial is the body fallback. `setup.sh` reports whether Roboto is installed. Hindi (`LANG = "hi"`) uses Kohinoor Devanagari, then Devanagari MT (both ship with macOS). No logo is ever drawn; ask for an approved file.
- Offline voice: the built-in `say` command (`say:Samantha` by default, `say:Lekha` for Hindi; `tts.py --list-voices`).
- Realistic voice: `edge-tts` → Microsoft's Edge read-aloud endpoint, `speech.platform.bing.com` (`en-US-AvaNeural`; Hindi `hi-IN-SwaraNeural` / `hi-IN-MadhurNeural`).

No admin rights and nothing system-wide: packages go into `--target` folders chosen at setup time (the session scratchpad by default).

## Files

```
SKILL.md                 workflow           README.md  (this)        GETTING_STARTED.md  for new users
requirements.in/.txt     Pillow + imageio-ffmpeg, hash-locked
requirements-voice.in/.txt  edge-tts + dependencies, hash-locked, separate folder
reference/demo-patterns.md  writing and pacing rules
reference/brand-defaults.md palette, fonts, overrides
templates/scenes.example.py worked example scene file
scripts/
  setup.sh        install both package sets, report ffmpeg + fonts
  common.py       ffmpeg discovery, local-file validation, probe, fonts
  prep.py         --probe / --crop: master.mp4 + contact sheets
  scenefile.py    ast-based scene-file loader (data only, never exec)
  render.py       --estimate / --preview / --guides / full render
  textshape.py    ImageDraw wrapper: complex scripts (Devanagari) rendered by ffmpeg drawtext
  tts.py          --prepare / --approved / offline synthesis / --list-voices
  voice_sandbox.py  isolated edge-tts worker (python -I)
  tts_say.sh      offline `say` helper (env-var input only)
  tts_voices.sh   list `say` voices
  mux.py          voice + music mix, web copy, check frames
  make_music.py   original ambient bed, stdlib only
```

## Security model

**Dependencies.** `requirements.txt` and `requirements-voice.txt` are generated with

```
uv pip compile requirements.in --generate-hashes --universal --python-version 3.11 -o requirements.txt
uv pip compile requirements-voice.in --generate-hashes --universal --python-version 3.11 -o requirements-voice.txt
```

and installed with `pip install --require-hashes --only-binary :all: --no-deps --target <dir>` (or `uv pip install` with the same flags when pip is absent). `setup.sh` stops on any checksum mismatch and refuses identical `--pylib`/`--voice` folders. Run `uvx pip-audit -r <file> --no-deps --disable-pip` on both after regenerating. Never hand-edit hashes. The main scripts never import anything from the voice folder; only the sandboxed worker does.

**ffmpeg.** Every ffmpeg input is opened with `-protocol_whitelist file` (`file,pipe` for the renderer's stdin, which is fed as `-i pipe:0`; `-i -` would select ffmpeg 7's `fd` protocol, which the whitelist rejects). `common.local_video()` / `local_audio()` accept only existing local files with the expected extensions; URLs and `pipe:` strings are refused.

**Scene files** are parsed as data by `scenefile.py` with `ast`, never executed. Allowed: literals, tuples, lists, dict displays, `dict(k=v)` and names defined earlier in the file. Anything else raises `SceneFileError` with file:line. Text from scene files is only ever drawn into frames or written to plain-text/VTT/Markdown outputs; nothing is interpolated into scripts or HTML.

**The voice path.**

1. *Approval gate.* `tts.py --prepare` writes `work/vo/outbound.txt` (exactly the lines that would be sent, whitespace collapsed), prints its SHA-256 and the warnings of a sensitive-text scanner (emails, spoken emails/domains, URLs/hostnames, long numbers, words like confidential/internal only/nda/password/secret/unreleased/roadmap/draft/do not share/proprietary/customer list). Nothing is sent. `--approved <sha256>` refuses unless the hash matches the file as it is now and the scene file's narration still equals it; any edit means a new prepare and a new approval.
2. *Isolated worker.* The send runs in `voice_sandbox.py` started as `python -I` in an empty folder with an environment of only `PATH`, `HOME` and `TMPDIR` (both set to the sandbox folder; macOS itself adds `__CF_USER_TEXT_ENCODING`, and Python's UTF-8 mode adds `LC_CTYPE`). The job is JSON on stdin: voice, rate and the approved lines. The worker never sees project paths, the recording, the transcript or the scene file.
3. *Allow-lists inside the worker,* installed before edge-tts is imported: DNS only for `speech.platform.bing.com:443` (resolved IPs recorded); `socket.connect` only to those IPs on 443 or to loopback ports the process bound itself; `open` for writing only under the sandbox folder, for reading only under the Python install, the voice package folder and the sandbox; `subprocess.Popen`, `os.system`, `os.exec*`, `os.spawn*`, `os.startfile`, `os.posix_spawn`, `ctypes.dlopen`, `ctypes.dlsym` and `webbrowser.open` denied. Every denial raises `PermissionError`, is collected and reported back.
4. *Self-test before every send.* Six probes (read `/etc/hosts`, write outside the sandbox, look up `example.com`, connect to an arbitrary IP on 443, `subprocess.run`, `os.system`) must all report `blocked`, or `tts.py` refuses to send.
5. *Audit log.* Every send appends a JSON line to `work/vo/sent_log.jsonl`: time, voice, rate, hash, scene ids, character count, resolved IPs, blocked attempts, result. Offline synthesis logs a line too (`offline: true`).
6. *Offline fallback.* `VOICE = "say:<Name>"` synthesises with macOS `say` through `tts_say.sh`, which takes all input from environment variables (never the command line). It is offered when Microsoft is unreachable and never switched to silently.

This is an **in-process sandbox, not an OS one**. It limits what this program does with the text; it cannot control what Microsoft does with it once received. That is why the approval step shows the exact outbound text and why confidential material belongs in bullets or cards (drawn locally), never in `vo`.

## Upgrading dependencies

1. Edit `requirements.in` / `requirements-voice.in` (names only, no hashes).
2. Regenerate the lock files with the `uv pip compile` commands above.
3. `uvx pip-audit -r requirements.txt --no-deps --disable-pip` and the same for the voice file.
4. Re-run `setup.sh` into fresh folders and run the test chain (below).
5. After an edge-tts upgrade, check that it still talks only to `speech.platform.bing.com`: run a send and read `resolved_ips` and `blocked_attempts` in `sent_log.jsonl`. A new host shows up as a blocked DNS lookup and the send fails rather than leaking.

## Test chain

Offline first: `setup.sh` → `prep.py --probe/--crop` → `render.py --estimate/--preview` → `tts.py` with `say:` → `render.py` → `mux.py --music generate --check ...`, then view the check frames. Online: `tts.py --prepare` → approval → `tts.py --approved` → re-render and mux. Also confirm that a wrong hash and an edited `outbound.txt` are refused, and that `scenefile.py` rejects imports, attribute access, calls other than `dict`, `**` unpacking and undefined names.

## Languages

English and Hindi. A language is: a `LANG_DEFAULTS` entry in `scenefile.py` (default voice, rate, pacing), a font table in `common.FONT_FILES_BY_LANG`, `UI_STRINGS` and `WPS_BY_LANG` in `render.py`, `WPS_BY_LANG` (and, for `say`, `SAY_BASE_WPM_BY_VOICE`) in `tts.py`, and scanner words in `tts.SENSITIVE_WORDS_HI`-style lists. Nothing else is language-specific.

**Why Hindi text goes through ffmpeg.** The Pillow wheel shapes complex scripts only with libraqm, which on macOS needs a system libfribidi that a plain Mac does not have (and no package manager is assumed). Pillow's basic layout then puts vowel signs on the wrong side and breaks conjuncts. The bundled ffmpeg is built with libfreetype and libharfbuzz, so `textshape.Draw` renders any line containing complex-script characters once through `drawtext` into a grey mask (cached in `work/_text/`), measures it from the ink and pastes it with the requested colour; Latin text, and everything when raqm is present, still goes through Pillow unchanged (English output is byte-identical). Because HarfBuzz guesses the script from the first character, a Latin prefix (`AI रिपोर्ट`) is drawn by Pillow and the rest by ffmpeg. `drawtext` always opens face 0 of a `.ttc`, so Kohinoor's heavier faces are approximated with a thin same-colour border.

## Platform notes

The original design targeted Windows (PowerShell helpers, WinRT/SAPI voices). This build replaces them with `setup.sh`, `tts_say.sh`/`tts_voices.sh` and `say:` voices; `winrt:`/`sapi:` voice names are rejected with a pointer to `say:`. Scene files are still read as `utf-8-sig`, so files written on Windows with a BOM load unchanged.
