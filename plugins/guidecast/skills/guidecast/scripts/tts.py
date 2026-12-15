"""Narration synthesis with an approval gate.

    tts.py <scenes.py> <work> --prepare
        Write work/vo/outbound.txt: the EXACT text that would be sent, one line
        per scene with `vo` (whitespace collapsed), print its SHA-256 and the
        warnings of the sensitive-text scanner. Nothing is sent.

    tts.py <scenes.py> <work> --approved <sha256> --voice-lib <pylib-voice> [scene ids...]
        Refuse unless the hash matches outbound.txt as it is now (and the scene
        file still says the same), run the sandbox self-test and refuse if any
        probe is not blocked, then send the approved lines through the
        sandboxed worker, convert each MP3 to work/vo/<id>.wav, write
        durations.json, retry truncated clips, and append one line per send to
        work/vo/sent_log.jsonl.

    tts.py <scenes.py> <work> [scene ids...]
        With an offline VOICE ("say:<Name>") synthesise locally through
        tts_say.sh. Nothing leaves the machine; no approval needed.

    tts.py --list-voices

VOICE in the scene file: "edge:<EdgeVoice>" (online, Microsoft) or "say:<Name>"
(offline, macOS). RATE must match [+-]?\\d{1,2}%.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import common
from common import GuideCastError, PROTOCOL_FILE, run
import scenefile

HERE = Path(__file__).resolve().parent
ALLOWED_HOST = "speech.platform.bing.com"
RATE_RE = re.compile(r"[+-]?\d{1,2}%")
SAY_BASE_WPM = 175
SAY_BASE_WPM_BY_VOICE = {"lekha": 150}          # macOS Hindi voice reads slower at its natural rate
WPS_BY_LANG = {"en": 2.43, "hi": 2.0}           # Ava / Swara at +0 %, for the truncation check

SENSITIVE_WORDS = ["confidential", "internal only", "nda", "password", "secret", "unreleased", "roadmap",
                   "draft", "do not share", "proprietary", "customer list"]
# Hindi words are matched without \b: Python's \b does not see vowel signs as word characters.
SENSITIVE_WORDS_HI = ["गोपनीय", "पासवर्ड", "गुप्त", "आंतरिक", "रोडमैप", "अप्रकाशित", "एनडीए",
                      "साझा न करें", "ग्राहक सूची", "मसौदा", "ड्राफ्ट"]
SCANNERS = [
    ("sensitive word (Hindi)", re.compile("|".join(re.escape(w) for w in dict.fromkeys(SENSITIVE_WORDS_HI)))),
    ("email address", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("spoken email/domain", re.compile(r"\b[\w-]+\s+at\s+[\w-]+\s+dot\s+\w+\b|\b[\w-]+\s+dot\s+(?:com|net|org|io|co|uk|de|fr|ai|app|dev|test|edu|gov)\b", re.I)),
    ("URL/hostname", re.compile(r"https?://\S+|www\.\S+|\b[\w-]+\.(?:com|net|org|io|co|uk|de|fr|ai|app|dev|test|edu|gov|local|internal)\b", re.I)),
    ("long number", re.compile(r"(?:\d[\s-]?){7,}\d")),
    ("sensitive word", re.compile(r"\b(?:" + "|".join(re.escape(w) for w in SENSITIVE_WORDS) + r")\b", re.I)),
]


# ---------------------------------------------------------------- helpers ---
def parse_voice(voice: str) -> tuple[str, str]:
    if not isinstance(voice, str) or ":" not in voice:
        raise GuideCastError(f"VOICE must be 'edge:<Voice>' or 'say:<Name>', got {voice!r}")
    kind, name = voice.split(":", 1)
    kind, name = kind.strip().lower(), name.strip()
    if kind in ("winrt", "sapi"):
        raise GuideCastError(f"VOICE {voice!r} is a Windows voice; on macOS use 'say:Samantha' "
                             "(see tts.py --list-voices) or 'edge:en-US-AvaNeural'.")
    if kind not in ("edge", "say") or not name:
        raise GuideCastError(f"VOICE must be 'edge:<Voice>' or 'say:<Name>', got {voice!r}")
    if not re.fullmatch(r"[A-Za-z0-9 ()._-]+", name):
        raise GuideCastError(f"voice name {name!r} has unexpected characters")
    return kind, name


def check_rate(rate: str) -> int:
    if not isinstance(rate, str) or not RATE_RE.fullmatch(rate.strip()):
        raise GuideCastError(f"RATE must match [+-]?\\d{{1,2}}%, got {rate!r}")
    return int(rate.strip().rstrip("%"))


def vo_lines(env: dict) -> list[tuple[str, str]]:
    out = []
    for sc in env["SCENES"]:
        vo = sc.get("vo")
        if vo:
            out.append((sc["id"], " ".join(str(vo).split())))
    return out


def outbound_text(lines) -> str:
    return "".join(text + "\n" for _, text in lines)


def sha256(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def scan(lines) -> list[str]:
    warnings = []
    for n, (sid, text) in enumerate(lines, 1):
        for label, rx in SCANNERS:
            for m in rx.finditer(text):
                warnings.append(f"line {n} (scene {sid}): {label}: {m.group(0)!r}")
    return warnings


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 1)


def expected_seconds(text: str, pct: int, lang: str = "en") -> float:
    return len(text.split()) / (WPS_BY_LANG.get(lang, 2.43) * (1 + pct / 100))


def write_durations(vo_dir: Path, ids_done: list[str]) -> dict:
    path = vo_dir / "durations.json"
    durs = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    for sid in ids_done:
        durs[sid] = round(wav_seconds(vo_dir / f"{sid}.wav"), 3)
    path.write_text(json.dumps(durs, indent=1), encoding="utf-8")
    return durs


def log_send(vo_dir: Path, entry: dict) -> None:
    entry = dict(time=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **entry)
    with open(vo_dir / "sent_log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def select(lines, ids: list[str]):
    if not ids:
        return lines
    known = {sid for sid, _ in lines}
    bad = [i for i in ids if i not in known]
    if bad:
        raise GuideCastError(f"no narration for scene id(s): {', '.join(bad)}")
    return [(sid, t) for sid, t in lines if sid in ids]


# ---------------------------------------------------------------- prepare ---
def do_prepare(env: dict, work: Path) -> int:
    kind, name = parse_voice(env["VOICE"])
    check_rate(env["RATE"])
    lines = vo_lines(env)
    vo_dir = work / "vo"
    vo_dir.mkdir(parents=True, exist_ok=True)
    text = outbound_text(lines)
    (vo_dir / "outbound.txt").write_text(text, encoding="utf-8")
    print(f"wrote {vo_dir / 'outbound.txt'}: {len(lines)} line(s), {sum(len(t) for _, t in lines)} characters")
    print(f"voice {env['VOICE']} rate {env['RATE']}")
    print(f"SHA-256 {sha256(text)}")
    if kind == "say":
        print("VOICE is offline (macOS say): nothing will be sent; run tts.py without --approved.")
    else:
        print(f"Sending would transmit ONLY these lines to {ALLOWED_HOST} (Microsoft). Nothing has been sent.")
    warnings = scan(lines)
    if warnings:
        print(f"\n{len(warnings)} WARNING(S) from the sensitive-text scanner:")
        for w in warnings:
            print("  " + w)
    else:
        print("\nsensitive-text scanner: no warnings")
    return 0


# ------------------------------------------------------------ sandbox run ---
def sandbox_env(sandbox: Path) -> dict:
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(sandbox), "TMPDIR": str(sandbox)}


def run_worker(python: str, voice_lib: Path, sandbox: Path, job: dict, log: Path) -> dict:
    cmd = [python, "-I", str(HERE / "voice_sandbox.py"), str(voice_lib), str(sandbox)]
    proc = subprocess.run(cmd, input=json.dumps(job), capture_output=True, text=True,
                          cwd=str(sandbox), env=sandbox_env(sandbox), check=False, timeout=600)
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(f"$ {' '.join(cmd)}\n[job keys: {', '.join(job)}]\n{proc.stderr}\n")
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise GuideCastError(f"the voice worker gave no result (exit {proc.returncode}); "
                             f"stderr tail:\n{proc.stderr[-600:]}")


def do_approved(env: dict, work: Path, approved: str, voice_lib: str, ids: list[str], python: str) -> int:
    kind, name = parse_voice(env["VOICE"])
    pct = check_rate(env["RATE"])
    if kind != "edge":
        raise GuideCastError(f"VOICE is {env['VOICE']!r} (offline); --approved is only for 'edge:' voices")
    vlib = Path(voice_lib).resolve()
    if not (vlib / "edge_tts").is_dir():
        raise GuideCastError(f"edge-tts is not installed in {vlib}; run setup.sh --voice")
    vo_dir = work / "vo"
    outbound = vo_dir / "outbound.txt"
    if not outbound.exists():
        raise GuideCastError("work/vo/outbound.txt not found; run --prepare first")
    current = outbound.read_text(encoding="utf-8")
    lines = vo_lines(env)
    if outbound_text(lines) != current:
        raise GuideCastError("the scene file's narration no longer matches outbound.txt; "
                             "run --prepare again and get a new approval")
    actual = sha256(current)
    if approved.strip().lower() != actual:
        raise GuideCastError(f"approval hash does not match outbound.txt as it is now\n"
                             f"  given : {approved.strip()}\n  actual: {actual}\nrun --prepare again and approve the new text")
    chosen = select(lines, ids)

    sandbox = (vo_dir / "_sandbox").resolve()   # absolute: the worker's cwd is the sandbox itself
    if sandbox.exists():
        shutil.rmtree(sandbox)
    sandbox.mkdir(parents=True)
    log = vo_dir / "tts.log"

    # self-test
    st = run_worker(python, vlib, sandbox, {"selftest": True}, log)
    probes = st.get("selftest") or {}
    print("sandbox self-test:")
    for k, v in probes.items():
        print(f"  {k:<28} {v}")
    print(f"  worker environment: {', '.join(st.get('env') or [])}")
    if not st.get("ok") or len(probes) < 6 or any(v != "blocked" for v in probes.values()):
        shutil.rmtree(sandbox, ignore_errors=True)
        raise GuideCastError("sandbox self-test FAILED: something was not blocked; nothing was sent")

    # send
    job = {"voice": name, "rate": env["RATE"], "lines": [{"id": sid, "text": t} for sid, t in chosen]}
    print(f"sending {len(chosen)} line(s), {sum(len(t) for _, t in chosen)} characters to {ALLOWED_HOST} ...")
    res = run_worker(python, vlib, sandbox, job, log)
    blocked = list(st.get("blocked") or [])  # the self-test's own probes
    blocked_send = list(res.get("blocked") or [])
    entry = dict(voice=env["VOICE"], rate=env["RATE"], hash=actual, scene_ids=[sid for sid, _ in chosen],
                 characters=sum(len(t) for _, t in chosen), resolved_ips=res.get("resolved_ips"),
                 blocked_attempts=blocked_send, selftest="passed", ok=bool(res.get("ok")), error=res.get("error"))
    log_send(vo_dir, entry)
    if blocked_send:
        print(f"WARNING: the worker attempted {len(blocked_send)} blocked action(s): {blocked_send}")
    if not res.get("ok"):
        shutil.rmtree(sandbox, ignore_errors=True)
        raise GuideCastError(f"voice worker failed: {res.get('error')}. "
                             "If Microsoft is unreachable, the offline voice (VOICE = \"say:Samantha\") is available.")
    errors = dict(res.get("errors") or {})
    clips = dict(res.get("clips") or {})

    # convert, measure, retry truncated
    ff = common.ffmpeg()
    done, retry = [], []
    for sid, text in chosen:
        mp3 = sandbox / clips.get(sid, "")
        if sid not in clips or not mp3.exists() or mp3.stat().st_size < 200:
            retry.append(sid)
            continue
        wav = vo_dir / f"{sid}.wav"
        r = run([ff, "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE, "-i", str(mp3),
                 "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(wav)], log=log, check=False)
        if r.returncode != 0 or not wav.exists():
            retry.append(sid)
            continue
        secs = wav_seconds(wav)
        if secs < 0.55 * expected_seconds(text, pct, env.get("LANG", "en")):
            print(f"  {sid}: clip looks truncated ({secs:.1f} s for {len(text.split())} words); will retry")
            retry.append(sid)
            continue
        done.append(sid)
        print(f"  {sid}: {secs:.1f} s")
    if retry:
        print(f"retrying {len(retry)} clip(s): {', '.join(retry)}")
        job2 = {"voice": name, "rate": env["RATE"], "lines": [{"id": sid, "text": t} for sid, t in chosen if sid in retry]}
        res2 = run_worker(python, vlib, sandbox, job2, log)
        log_send(vo_dir, dict(voice=env["VOICE"], rate=env["RATE"], hash=actual, scene_ids=retry,
                              characters=sum(len(t) for sid, t in chosen if sid in retry), retry=True,
                              resolved_ips=res2.get("resolved_ips"), blocked_attempts=res2.get("blocked") or [],
                              ok=bool(res2.get("ok")), error=res2.get("error")))
        clips2 = dict(res2.get("clips") or {})
        errors.update(res2.get("errors") or {})
        for sid in list(retry):
            mp3 = sandbox / clips2.get(sid, "")
            if sid in clips2 and mp3.exists():
                wav = vo_dir / f"{sid}.wav"
                r = run([ff, "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE, "-i", str(mp3),
                         "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(wav)], log=log, check=False)
                if r.returncode == 0 and wav.exists():
                    done.append(sid)
                    retry.remove(sid)
                    print(f"  {sid}: {wav_seconds(wav):.1f} s (retry)")
    shutil.rmtree(sandbox, ignore_errors=True)
    if done:
        write_durations(vo_dir, done)
    failed = [sid for sid, _ in chosen if sid not in done]
    print(f"done: {len(done)} clip(s) in {vo_dir}; durations.json updated; audit log {vo_dir / 'sent_log.jsonl'}")
    if failed:
        print("FAILED: " + ", ".join(f"{sid} ({errors.get(sid, 'no clip')})" for sid in failed))
        print("If Microsoft's service is unreachable, the offline voice is available: VOICE = \"say:Samantha\".")
        return 1
    return 0


# ---------------------------------------------------------------- offline ---
def do_offline(env: dict, work: Path, ids: list[str]) -> int:
    kind, name = parse_voice(env["VOICE"])
    pct = check_rate(env["RATE"])
    if kind != "say":
        raise GuideCastError(f"VOICE {env['VOICE']!r} is an online voice: run --prepare, get approval, then --approved <sha256>")
    lines = select(vo_lines(env), ids)
    vo_dir = work / "vo"
    vo_dir.mkdir(parents=True, exist_ok=True)
    wpm = int(round(SAY_BASE_WPM_BY_VOICE.get(name.lower(), SAY_BASE_WPM) * (1 + pct / 100)))
    helper = HERE / "tts_say.sh"
    done = []
    print(f"offline voice say:{name} at {wpm} wpm; nothing leaves the machine")
    for sid, text in lines:
        wav = vo_dir / f"{sid}.wav"
        env_vars = dict(PATH=os.environ.get("PATH", "/usr/bin:/bin"), HOME=os.environ.get("HOME", ""),
                        GC_TEXT=text, GC_VOICE=name, GC_WPM=str(wpm), GC_OUT=str(wav))
        proc = subprocess.run(["/bin/bash", str(helper)], env=env_vars, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not wav.exists():
            raise GuideCastError(f"say failed for scene {sid}: {proc.stderr.strip()[-300:]}")
        done.append(sid)
        print(f"  {sid}: {wav_seconds(wav):.1f} s")
    write_durations(vo_dir, done)
    log_send(vo_dir, dict(voice=env["VOICE"], rate=env["RATE"], scene_ids=done, offline=True, sent_to="nothing (local say)",
                          characters=sum(len(t) for _, t in lines)))
    print(f"done: {len(done)} clip(s) in {vo_dir}; durations.json updated")
    return 0


def list_voices() -> int:
    print("Online (Microsoft, needs approval): edge:en-US-AvaNeural (default), edge:en-US-AndrewNeural, "
          "edge:en-GB-SoniaNeural, edge:en-AU-NatashaNeural ...")
    print("\nOffline (macOS say, nothing sent); use as VOICE = \"say:<Name>\":")
    proc = subprocess.run(["/bin/bash", str(HERE / "tts_voices.sh")], capture_output=True, text=True, check=False)
    for ln in proc.stdout.splitlines():
        if re.search(r"\ben_(US|GB|AU|IE|IN|ZA)\b", ln):
            print("  " + ln)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GuideCast narration synthesis with an approval gate.")
    ap.add_argument("scenes", nargs="?")
    ap.add_argument("work", nargs="?")
    ap.add_argument("ids", nargs="*", help="scene ids to synthesise (default: all with vo)")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--approved", metavar="SHA256")
    ap.add_argument("--voice-lib", metavar="DIR")
    ap.add_argument("--python", default=sys.executable, help="interpreter for the sandbox worker")
    ap.add_argument("--list-voices", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.list_voices:
            return list_voices()
        if not a.scenes or not a.work:
            ap.error("scenes.py and work are required")
        env = scenefile.load(a.scenes)
        work = Path(a.work)
        if a.prepare:
            return do_prepare(env, work)
        if a.approved:
            if not a.voice_lib:
                ap.error("--approved needs --voice-lib <pylib-voice>")
            return do_approved(env, work, a.approved, a.voice_lib, a.ids, a.python)
        return do_offline(env, work, a.ids)
    except (GuideCastError, scenefile.SceneFileError) as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
