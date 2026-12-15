"""Shared helpers for the GuideCast scripts.

* ffmpeg()      -- locate ffmpeg (system PATH first, imageio-ffmpeg bundle second),
                   print which one was found and its version, warn below 7.1.
* local_video() -- accept only an existing local .mp4/.mov/.mkv/.webm file.
* probe()       -- stream info for a local video (duration, size, fps, audio).

Every ffmpeg *input* in GuideCast is opened with PROTOCOL_FILE (or
PROTOCOL_FILE_PIPE for the renderer's stdin), so ffmpeg can never be talked
into fetching http/tcp/data URLs through a file argument.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
MIN_FFMPEG = (7, 1)
PROTOCOL_FILE = ["-protocol_whitelist", "file"]
PROTOCOL_FILE_PIPE = ["-protocol_whitelist", "file,pipe"]

_FOUND: dict[str, str | None] = {}


class GuideCastError(Exception):
    """A user-facing error: print the message, no traceback."""


# ---------------------------------------------------------------- ffmpeg ---
def _version_tuple(exe: str) -> tuple[int, int] | None:
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True,
                             check=False, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"ffmpeg version\s+n?v?(\d+)\.(\d+)", out)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def ffmpeg(quiet: bool = False) -> str:
    """Return the ffmpeg executable to use, printing where it came from."""
    if "ffmpeg" in _FOUND and _FOUND["ffmpeg"]:
        return _FOUND["ffmpeg"]
    exe = shutil.which("ffmpeg")
    source = "system PATH"
    if not exe:
        try:
            import imageio_ffmpeg  # type: ignore
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            source = "imageio-ffmpeg bundle"
        except Exception as e:  # noqa: BLE001
            raise GuideCastError(
                "ffmpeg not found on PATH and imageio-ffmpeg is not importable "
                f"({e}). Run setup.sh and set PYTHONPATH to the pylib folder.")
    ver = _version_tuple(exe)
    vtxt = f"{ver[0]}.{ver[1]}" if ver else "unknown"
    if not quiet:
        print(f"ffmpeg: {exe}  ({source}, version {vtxt})")
    if ver is None:
        print("WARNING: could not read the ffmpeg version; 7.1 or newer is expected.", file=sys.stderr)
    elif ver < MIN_FFMPEG:
        print(f"WARNING: ffmpeg {vtxt} is older than {MIN_FFMPEG[0]}.{MIN_FFMPEG[1]}; "
              "filters used by GuideCast may be missing.", file=sys.stderr)
    _FOUND["ffmpeg"] = exe
    return exe


def ffprobe() -> str | None:
    """A system ffprobe if there is one (the imageio bundle has none)."""
    return shutil.which("ffprobe")


def run(cmd: list[str], *, log: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """Run a command, capturing output; on failure show the tail of stderr."""
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False)
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("$ " + " ".join(cmd) + "\n" + proc.stdout + proc.stderr + "\n")
    if check and proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise GuideCastError(f"command failed ({proc.returncode}): {cmd[0]} ...\n{tail}")
    return proc


# ------------------------------------------------------------ local video ---
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def local_video(path: str | os.PathLike) -> str:
    """Return the absolute path of an existing local video file, or raise."""
    s = str(path).strip()
    if not s or s == "-" or s.startswith("pipe:") or _SCHEME.match(s) and not Path(s).exists():
        raise GuideCastError(f"not a local video file: {s!r} (URLs and pipes are not accepted)")
    p = Path(s).expanduser()
    if not p.is_file():
        raise GuideCastError(f"video file not found: {p}")
    if p.suffix.lower() not in VIDEO_EXTS:
        raise GuideCastError(f"unsupported video type {p.suffix!r}; expected one of "
                             + ", ".join(sorted(VIDEO_EXTS)))
    return str(p.resolve())


def local_audio(path: str | os.PathLike) -> str:
    s = str(path).strip()
    if not s or s == "-" or s.startswith("pipe:") or _SCHEME.match(s) and not Path(s).exists():
        raise GuideCastError(f"not a local audio file: {s!r}")
    p = Path(s).expanduser()
    if not p.is_file():
        raise GuideCastError(f"audio file not found: {p}")
    if p.suffix.lower() not in {".mp3", ".wav", ".m4a"}:
        raise GuideCastError(f"unsupported audio type {p.suffix!r}; expected .mp3, .wav or .m4a")
    return str(p.resolve())


# ------------------------------------------------------------------ probe ---
def probe(video: str) -> dict:
    """Stream info: {duration, width, height, fps, has_audio, raw}."""
    video = local_video(video)
    exe = ffprobe()
    if exe:
        proc = run([exe, "-v", "error", *PROTOCOL_FILE, "-print_format", "json",
                    "-show_format", "-show_streams", video])
        data = json.loads(proc.stdout)
        info = {"duration": float(data["format"].get("duration", 0)), "width": 0, "height": 0,
                "fps": 0.0, "has_audio": False, "raw": proc.stdout}
        for s in data["streams"]:
            if s["codec_type"] == "video" and not info["width"]:
                info["width"], info["height"] = int(s["width"]), int(s["height"])
                num, den = (s.get("avg_frame_rate") or "0/1").split("/")
                info["fps"] = float(num) / float(den) if float(den) else 0.0
            elif s["codec_type"] == "audio":
                info["has_audio"] = True
        return info
    # No ffprobe: parse ffmpeg's banner for the file.
    proc = run([ffmpeg(quiet=True), "-hide_banner", *PROTOCOL_FILE, "-i", video], check=False)
    text = proc.stderr
    info = {"duration": 0.0, "width": 0, "height": 0, "fps": 0.0, "has_audio": False, "raw": text}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video:.*?\s(\d{2,5})x(\d{2,5})[,\s].*?(\d+(?:\.\d+)?)\s*fps", text, re.S)
    if m:
        info["width"], info["height"], info["fps"] = int(m.group(1)), int(m.group(2)), float(m.group(3))
    else:
        m = re.search(r"Video:.*?\s(\d{2,5})x(\d{2,5})", text)
        if m:
            info["width"], info["height"] = int(m.group(1)), int(m.group(2))
    info["has_audio"] = bool(re.search(r"Stream #\d+:\d+.*Audio:", text))
    if not info["width"]:
        raise GuideCastError("could not read stream info from ffmpeg output:\n" + text[-800:])
    return info


# ------------------------------------------------------------------ fonts ---
_FONT_DIRS = [os.path.expanduser("~/Library/Fonts"), "/Library/Fonts",
              "/System/Library/Fonts/Supplemental", "/System/Library/Fonts",
              "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts"]
FONT_FILES = {
    # role: candidates in order of preference (regular, bold). "file.ttc#3" = face 3 of a collection.
    "display": (["Georgia.ttf", "DejaVuSerif.ttf"], ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"]),
    "body": (["Roboto-Regular.ttf", "Roboto[wdth,wght].ttf", "Arial.ttf", "DejaVuSans.ttf"],
             ["Roboto-Bold.ttf", "Roboto[wdth,wght].ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"]),
}
# Per-language font tables. Georgia/Arial have no Devanagari glyphs, so Hindi uses the Mac's
# Kohinoor Devanagari (Latin glyphs included), then Devanagari MT, then Noto if someone installed it.
FONT_FILES_BY_LANG = {
    "en": FONT_FILES,
    "hi": {
        "display": (["Kohinoor.ttc#0", "DevanagariMT.ttc#0", "NotoSansDevanagari-Regular.ttf"],
                    ["Kohinoor.ttc#3", "DevanagariMT.ttc#1", "NotoSansDevanagari-Bold.ttf"]),
        "body": (["Kohinoor.ttc#0", "DevanagariMT.ttc#0", "NotoSansDevanagari-Regular.ttf"],
                 ["Kohinoor.ttc#2", "DevanagariMT.ttc#1", "NotoSansDevanagari-Bold.ttf"]),
    },
}
LANGS = tuple(FONT_FILES_BY_LANG)
LANG = "en"            # set by render.py from the scene file's LANG


def set_lang(lang: str) -> None:
    global LANG
    if lang not in FONT_FILES_BY_LANG:
        raise GuideCastError(f"LANG must be one of {', '.join(LANGS)}, got {lang!r}")
    LANG = lang


_FONT_CACHE: dict = {}


def split_face(spec: str) -> tuple[str, int]:
    """'Kohinoor.ttc#3' -> ('Kohinoor.ttc', 3); plain names have face 0."""
    if "#" in spec:
        name, _, idx = spec.rpartition("#")
        if idx.isdigit():
            return name, int(idx)
    return spec, 0


def find_font_file(names: list[str]) -> str | None:
    """First candidate that exists; keeps the '#face' suffix so load_font can pick the face."""
    for spec in names:
        name, idx = split_face(spec)
        if os.path.isabs(name) and os.path.isfile(name):
            return spec
        for d in _FONT_DIRS:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p + (f"#{idx}" if "#" in spec else "")
    return None


def load_font(role: str, size: int, bold: bool = False, override: str | None = None):
    """Pillow font for a brand role ('display' or 'body'); falls back to the default font."""
    from PIL import ImageFont  # imported lazily so common.py works without Pillow
    key = (role, size, bold, override, LANG)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    path = None
    if override:
        path = override if os.path.isfile(split_face(override)[0]) else find_font_file([override, override + ".ttf"])
    if not path:
        table = FONT_FILES_BY_LANG[LANG]
        reg, bld = table.get(role, table["body"])
        path = find_font_file(bld if bold else reg) or find_font_file(reg)
    try:
        if path:
            path, face = split_face(path)
            font = ImageFont.truetype(path, size, index=face)
        else:
            font = ImageFont.load_default(size)
        if path and "wght" in os.path.basename(path) and bold:
            try:
                font.set_variation_by_name("Bold")
            except Exception:  # noqa: BLE001
                pass
    except OSError:
        font = ImageFont.load_default(size)
    _FONT_CACHE[key] = font
    return font


def fmt_time(t: float, vtt: bool = False) -> str:
    """mm:ss or hh:mm:ss.mmm (VTT)."""
    if vtt:
        h, rem = divmod(max(0.0, t), 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"
    m, s = divmod(int(round(t)), 60)
    return f"{m:d}:{s:02d}"


if __name__ == "__main__":
    try:
        ffmpeg()
        print("ffprobe:", ffprobe() or "not on PATH (ffmpeg banner parsing will be used)")
    except GuideCastError as e:
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
