"""Join the rendered video with the voice track (and optional music) into the deliverable.

    mux.py <work> <output.mp4> [--music generate | --music <local .mp3/.wav/.m4a>]
           [--music-volume 0.25] [--seed 7] [--web-max-mb 14] [--check t1,t2,...]

* voice: work/voice.wav (assembled by render.py), loudness-normalised;
* music: an original ambient bed composed by make_music.py (--music generate)
  or a licensed local file, mixed with a sidechain duck under the voice
  (about -25 dB in pauses relative to speech; speech level unchanged);
* writes <output.mp4>, a web copy <name>-web.mp4 under --web-max-mb, and
  check frames <name>-check-<t>s.jpg at the given seconds;
* copies captions.vtt, steps.vtt and instructions.md next to the MP4.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import common
from common import GuideCastError, PROTOCOL_FILE, fmt_time, run

HERE = Path(__file__).resolve().parent


def duration_of(path: str) -> float:
    return common.probe(path)["duration"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mux a GuideCast render with voice and music.")
    ap.add_argument("work")
    ap.add_argument("output")
    ap.add_argument("--music", metavar="generate|FILE")
    ap.add_argument("--music-volume", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--web-max-mb", type=float, default=14.0)
    ap.add_argument("--check", metavar="t1,t2,...", default="")
    a = ap.parse_args(argv)
    try:
        return mux(Path(a.work), Path(a.output), a.music, a.music_volume, a.seed, a.web_max_mb, a.check)
    except GuideCastError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


def mux(work: Path, output: Path, music: str | None, music_vol: float, seed: int, web_max_mb: float, check: str) -> int:
    render = work / "render.mp4"
    if not render.exists():
        raise GuideCastError(f"{render} not found; run render.py first")
    if output.suffix.lower() != ".mp4":
        raise GuideCastError("output must end in .mp4")
    if not 0 <= music_vol <= 1:
        raise GuideCastError("--music-volume must be between 0 and 1")
    output.parent.mkdir(parents=True, exist_ok=True)
    ff = common.ffmpeg()
    log = work / "mux.log"
    video = common.local_video(str(render))
    vdur = duration_of(video)
    print(f"video {fmt_time(vdur)} ({vdur:.1f} s)")

    voice = work / "voice.wav"
    inputs = [*PROTOCOL_FILE, "-i", video]
    has_voice = voice.exists()
    if has_voice:
        inputs += [*PROTOCOL_FILE, "-i", str(common.local_audio(voice))]
    else:
        print("WARNING: work/voice.wav not found; the video will have music only or be silent.", file=sys.stderr)

    music_path = None
    if music:
        if music == "generate":
            music_path = work / "music.wav"
            print(f"composing {vdur + 2:.0f} s of ambient music (seed {seed}) ...")
            r = subprocess.run([sys.executable, str(HERE / "make_music.py"), str(music_path),
                                "--seconds", f"{vdur + 2:.1f}", "--seed", str(seed)],
                               capture_output=True, text=True, check=False)
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(r.stdout + r.stderr)
            if r.returncode != 0:
                raise GuideCastError("make_music.py failed:\n" + r.stderr[-500:])
        else:
            music_path = Path(common.local_audio(music))
        inputs += [*PROTOCOL_FILE, "-stream_loop", "-1", "-i", str(music_path)]

    # ---- filter graph
    parts = []
    if has_voice:
        parts.append("[1:a]aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11,aformat=channel_layouts=stereo[voice]")
    if music_path is not None:
        midx = 2 if has_voice else 1
        # 0.25 (default) puts the bed about 25 dB under the normalised speech level in pauses
        parts.append(f"[{midx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={music_vol * 0.33:.4f},"
                     f"afade=t=in:st=0:d=2,afade=t=out:st={max(0.0, vdur - 3):.2f}:d=3[bed]")
        if has_voice:
            # duck the bed under the voice: about -25 dB relative while speech is present
            parts.append("[voice]asplit=2[v1][v2]")
            parts.append("[bed][v1]sidechaincompress=threshold=0.02:ratio=12:attack=40:release=600:makeup=1[ducked]")
            parts.append("[ducked][v2]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false,aresample=48000[aout]")
        else:
            parts.append("[bed]aresample=48000[aout]")
    elif has_voice:
        parts.append("[voice]aresample=48000[aout]")  # loudnorm upsamples internally; bring it back to 48 kHz
    filter_complex = ";".join(parts)

    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", *inputs]
    if parts:
        cmd += ["-filter_complex", filter_complex, "-map", "0:v", "-map", "[aout]",
                "-c:a", "aac", "-b:a", "160k"]
    else:
        cmd += ["-map", "0:v", "-an"]
    cmd += ["-c:v", "copy", "-shortest", "-movflags", "+faststart", str(output)]
    print("muxing ...")
    run(cmd, log=log)
    size_mb = output.stat().st_size / 1e6
    print(f"wrote {output} ({size_mb:.1f} MB)")

    # ---- web copy under the size cap
    web = output.with_name(output.stem + "-web.mp4")
    if size_mb <= web_max_mb * 0.97:
        shutil.copyfile(output, web)
        print(f"web copy {web}: same encode ({size_mb:.1f} MB <= {web_max_mb} MB)")
    else:
        audio_kbps = 96
        target_bits = web_max_mb * 8e6 * 0.93
        vkbps = max(300, int(target_bits / vdur / 1000 - audio_kbps))
        print(f"web copy: two-pass encode at {vkbps} kbps video ...")
        passlog = str(work / "x264pass")
        base = [ff, "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE, "-i", str(output),
                "-c:v", "libx264", "-preset", "slow", "-b:v", f"{vkbps}k", "-maxrate", f"{int(vkbps * 1.3)}k",
                "-bufsize", f"{vkbps * 2}k", "-pix_fmt", "yuv420p", "-passlogfile", passlog]
        run(base + ["-pass", "1", "-an", "-f", "mp4", "/dev/null"], log=log)
        run(base + ["-pass", "2", "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart", str(web)], log=log)
        for f in work.glob("x264pass*"):
            f.unlink()
        wmb = web.stat().st_size / 1e6
        print(f"wrote {web} ({wmb:.1f} MB)")
        if wmb > web_max_mb:
            print(f"WARNING: the web copy is still over {web_max_mb} MB; lower --web-max-mb or shorten the video.", file=sys.stderr)

    # ---- check frames
    if check.strip():
        for tok in check.split(","):
            tok = tok.strip()
            if not tok:
                continue
            try:
                t = float(tok)
            except ValueError:
                raise GuideCastError(f"--check times must be numbers, got {tok!r}")
            if t > vdur:
                print(f"check frame {t}s is past the end ({vdur:.1f}s); skipped")
                continue
            frame = output.with_name(f"{output.stem}-check-{t:g}s.jpg")
            run([ff, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", *PROTOCOL_FILE,
                 "-i", str(output), "-frames:v", "1", "-q:v", "3", str(frame)], log=log)
            print("check frame", frame)

    # ---- companions
    for name in ("captions.vtt", "steps.vtt", "instructions.md"):
        src = work / name
        if src.exists():
            shutil.copyfile(src, output.with_name(name))
    print(f"copied captions.vtt, steps.vtt, instructions.md next to {output.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
