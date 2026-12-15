"""Prepare a recording for GuideCast.

    prep.py <recording> <work> --probe
        Print stream info and save work/probe.jpg (a frame from early in the
        recording) so the crop can be chosen.

    prep.py <recording> <work> --crop W:H:X:Y [--interval 5]
        Write work/master.mp4: the crop scaled to 1920x1080, original timeline
        kept (no trimming, no speed change). Then write contact sheets
        work/sheet-NN.jpg: 3x3 tiles of 640x360 taken every --interval seconds,
        timestamps burned in. Master pixel of a point on a tile:
            x = (tile_x - col*640) * 3,  y = (tile_y - row*360) * 3

Only existing local .mp4/.mov/.mkv/.webm files are accepted.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
from pathlib import Path

import common
from common import GuideCastError, PROTOCOL_FILE, fmt_time, run

TILE_W, TILE_H, GRID = 640, 360, 3


def do_probe(video: str, work: Path) -> int:
    info = common.probe(video)
    work.mkdir(parents=True, exist_ok=True)
    t = min(5.0, info["duration"] * 0.1) if info["duration"] else 0.0
    out = work / "probe.jpg"
    run([common.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}",
         *PROTOCOL_FILE, "-i", video, "-frames:v", "1", "-q:v", "2", str(out)],
        log=work / "prep.log")
    print(f"recording : {video}")
    print(f"duration  : {fmt_time(info['duration'])} ({info['duration']:.1f} s)")
    print(f"size      : {info['width']}x{info['height']}  fps {info['fps']:.2f}  "
          f"audio {'yes' if info['has_audio'] else 'no'}")
    w, h = info["width"], info["height"]
    if w and h:
        # a few 16:9 crop suggestions
        full_h = int(w * 9 / 16)
        if full_h <= h:
            y = (h - full_h) // 2
            print(f"16:9 crops: full width  --crop {w}:{full_h}:0:{y}")
        full_w = int(h * 16 / 9)
        if full_w <= w:
            x = (w - full_w) // 2
            print(f"            full height --crop {full_w}:{h}:{x}:0")
    print(f"probe frame at {fmt_time(t)}: {out}")
    (work / "probe.json").write_text(json.dumps({k: v for k, v in info.items() if k != "raw"}, indent=1))
    return 0


def parse_crop(s: str, info: dict) -> tuple[int, int, int, int]:
    m = re.fullmatch(r"(\d+):(\d+):(\d+):(\d+)", s.strip())
    if not m:
        raise GuideCastError("--crop must be W:H:X:Y in source pixels")
    w, h, x, y = map(int, m.groups())
    if w < 16 or h < 9:
        raise GuideCastError("crop is too small")
    if x + w > info["width"] or y + h > info["height"]:
        raise GuideCastError(f"crop {s} exceeds the {info['width']}x{info['height']} frame")
    ratio = (w / h) / (16 / 9)
    if abs(ratio - 1) > 0.01:
        fixed_h = int(round(w * 9 / 16))
        print(f"WARNING: crop {w}x{h} is not 16:9; the master will be stretched by "
              f"{abs(ratio - 1) * 100:.1f}%. For an exact fit use H={fixed_h} (or W={int(round(h * 16 / 9))}).",
              file=sys.stderr)
    if w % 2 or h % 2:
        raise GuideCastError("crop width and height must be even numbers")
    return w, h, x, y


def do_crop(video: str, work: Path, crop: str, interval: float) -> int:
    info = common.probe(video)
    w, h, x, y = parse_crop(crop, info)
    work.mkdir(parents=True, exist_ok=True)
    master = work / "master.mp4"
    log = work / "prep.log"
    print(f"writing master {master} (crop {w}:{h}:{x}:{y} -> 1920x1080) ...")
    run([common.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE, "-i", video,
         "-vf", f"crop={w}:{h}:{x}:{y},scale=1920:1080:flags=lanczos,format=yuv420p",
         "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-movflags", "+faststart",
         str(master)], log=log)
    minfo = common.probe(str(master))
    print(f"master    : {minfo['width']}x{minfo['height']}  {fmt_time(minfo['duration'])}  fps {minfo['fps']:.2f}")

    # contact sheets
    tiles = work / "tiles"
    if tiles.exists():
        shutil.rmtree(tiles)
    tiles.mkdir()
    for old in work.glob("sheet-*.jpg"):
        old.unlink()
    run([common.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE, "-i", str(master),
         "-vf", f"fps=1/{interval},scale={TILE_W}:{TILE_H}", "-start_number", "0",
         str(tiles / "%05d.png")], log=log)
    from PIL import Image, ImageDraw
    files = sorted(tiles.glob("*.png"))
    font = common.load_font("body", 22, bold=True)
    per_sheet = GRID * GRID
    n_sheets = math.ceil(len(files) / per_sheet)
    for s in range(n_sheets):
        sheet = Image.new("RGB", (TILE_W * GRID, TILE_H * GRID), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for k in range(per_sheet):
            idx = s * per_sheet + k
            if idx >= len(files):
                break
            tile = Image.open(files[idx]).convert("RGB")
            col, row = k % GRID, k // GRID
            ox, oy = col * TILE_W, row * TILE_H
            sheet.paste(tile, (ox, oy))
            label = f" {fmt_time(idx * interval)} "
            tw = d.textlength(label, font=font)
            d.rectangle([ox + 6, oy + TILE_H - 36, ox + 6 + tw + 4, oy + TILE_H - 6], fill=(0, 0, 0))
            d.text((ox + 8, oy + TILE_H - 34), label, fill=(255, 214, 0), font=font)
            d.rectangle([ox, oy, ox + TILE_W - 1, oy + TILE_H - 1], outline=(60, 60, 60))
        out = work / f"sheet-{s:02d}.jpg"
        sheet.save(out, quality=88)
    shutil.rmtree(tiles)
    print(f"contact sheets: {n_sheets} x sheet-NN.jpg, one tile every {interval:g} s "
          f"({len(files)} tiles). Master pixel = (tile_x - col*640)*3, (tile_y - row*360)*3.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Probe or crop a recording for GuideCast.")
    ap.add_argument("recording")
    ap.add_argument("work")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", action="store_true")
    g.add_argument("--crop", metavar="W:H:X:Y")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between contact-sheet tiles")
    a = ap.parse_args(argv)
    try:
        video = common.local_video(a.recording)
        work = Path(a.work)
        if a.probe:
            return do_probe(video, work)
        if a.interval <= 0:
            raise GuideCastError("--interval must be positive")
        return do_crop(video, work, a.crop, a.interval)
    except GuideCastError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
