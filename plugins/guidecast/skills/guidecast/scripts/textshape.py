"""Text drawing that shapes complex scripts (Devanagari and friends) correctly.

Pillow only shapes complex scripts when it was built with libraqm, and the
PyPI wheel on macOS loads libraqm only if libfribidi is installed system-wide,
which it is not on a plain Mac. Without it, Hindi vowel signs land on the
wrong side of their consonant and conjuncts do not form.

The bundled ffmpeg has libfreetype + libharfbuzz, so its `drawtext` filter
shapes Devanagari properly. This module wraps Pillow's ImageDraw: Latin text
(and everything when raqm is available) goes straight to Pillow, unchanged;
text with complex-script characters is rendered once by ffmpeg into a grey
coverage mask, cached under <work>/_text/, and pasted with the requested fill.

    d = textshape.Draw(img)        # instead of ImageDraw.Draw(img)
    d.text((x, y), "विश्लेषण", font=font, fill=(0, 0, 0))
    d.textlength("विश्लेषण", font=font)

Everything else (line, rectangle, ellipse, ...) is delegated to ImageDraw.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import common
from common import GuideCastError, PROTOCOL_FILE

# Scripts whose glyphs reorder or combine: Hebrew/Arabic block through Indic, Thai/Lao, Myanmar, Khmer.
COMPLEX_RE = re.compile(r"[֐-ࣿऀ-෿฀-໿က-႟ក-៿]")

_cache_dir: Path | None = None
_mem: dict = {}
_raqm: bool | None = None


def configure(cache_dir: Path) -> None:
    """Where ffmpeg-rendered masks are kept between runs (work/_text)."""
    global _cache_dir
    _cache_dir = Path(cache_dir)
    _cache_dir.mkdir(parents=True, exist_ok=True)


def has_raqm() -> bool:
    global _raqm
    if _raqm is None:
        try:
            from PIL import features
            _raqm = bool(features.check("raqm"))
        except Exception:  # noqa: BLE001
            _raqm = False
    return _raqm


def needs_shaping(text: str) -> bool:
    return bool(text) and not has_raqm() and COMPLEX_RE.search(text) is not None


def split_prefix(text: str) -> tuple[str, str]:
    """('Latin prefix', 'rest starting with a complex-script char').

    drawtext/harfbuzz guesses the script from the first character, so a line that
    starts with Latin ("AI रिपोर्ट") would be shaped as Latin and come out wrong.
    The Latin prefix is drawn by Pillow (Kohinoor has Latin glyphs); the rest,
    which now starts with Devanagari, is shaped by ffmpeg. Latin inside or after
    a Devanagari run renders fine under the Devanagari guess.
    """
    m = COMPLEX_RE.search(text)
    return (text[:m.start()], text[m.start():]) if m else (text, "")


def _font_file(font) -> tuple[str, int, int]:
    path = getattr(font, "path", None)
    if not path or not os.path.isfile(path):
        raise GuideCastError("the Hindi text renderer needs a TrueType font file; "
                             "install Kohinoor Devanagari or set BRAND fonts to a .ttf/.ttc")
    return path, int(getattr(font, "size", 32)), int(getattr(font, "index", 0) or 0)


def _render_mask(text: str, font):
    """Grey 'L' image: white = ink. Origin of the text's ascender box is at (PAD, PAD)."""
    from PIL import Image
    path, size, face = _font_file(font)
    key = hashlib.sha256(f"{path}\0{face}\0{size}\0{text}".encode()).hexdigest()[:24]
    if key in _mem:
        return _mem[key]
    png = (_cache_dir / f"{key}.png") if _cache_dir else None
    if png and png.exists():
        img = Image.open(png).convert("L")
        _mem[key] = img
        return img
    pad = size                                   # room for marks above/below and left bearings
    w = int(len(text) * size * 1.1) + 2 * pad + size
    h = int(size * 1.8) + 2 * pad
    # Faux bold for the heavier faces: drawtext always opens face 0 of a .ttc,
    # so Kohinoor Bold/Semibold are approximated with a thin same-colour border.
    border = {0: 0, 1: 1, 2: max(1, round(size / 40)), 3: max(1, round(size / 28))}.get(face, 0)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False,
                                     dir=str(_cache_dir) if _cache_dir else None) as fh:
        fh.write(text)
        txt = fh.name
    out = str(png) if png else os.path.join(tempfile.gettempdir(), f"gc-text-{key}.png")
    ff = common.ffmpeg(quiet=True)
    vf = (f"drawtext=fontfile={_esc(path)}:textfile={_esc(txt)}:fontsize={size}"
          f":fontcolor=white:borderw={border}:bordercolor=white:x={pad}:y={pad}")
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE,
           "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r=1,format=gray",
           "-vf", vf, "-frames:v", "1", "-f", "image2", out]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
    finally:
        try:
            os.unlink(txt)
        except OSError:
            pass
    if proc.returncode != 0 or not os.path.exists(out):
        raise GuideCastError("ffmpeg drawtext failed while rendering Hindi text:\n" + proc.stderr[-600:])
    img = Image.open(out).convert("L")
    img.load()
    if not png:
        os.unlink(out)
    _mem[key] = img
    return img


def _esc(path: str) -> str:
    """Escape a path for a drawtext option value (filter-graph quoting)."""
    return path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")


def _ink_bbox(mask):
    return mask.getbbox()


class Draw:
    """Drop-in for ImageDraw.Draw(img) whose text()/textlength() shape complex scripts."""

    def __init__(self, img):
        from PIL import ImageDraw
        self._img = img
        self._d = ImageDraw.Draw(img)

    def __getattr__(self, name):
        return getattr(self._d, name)

    # -- measuring --------------------------------------------------------
    def textlength(self, text, font=None, *a, **kw):
        if not needs_shaping(text):
            return self._d.textlength(text, font=font, *a, **kw)
        prefix, rest = split_prefix(text)
        lead = self._d.textlength(prefix, font=font) if prefix else 0.0
        mask = _render_mask(rest, font)
        bbox = _ink_bbox(mask)
        if not bbox:
            return lead
        pad = _font_file(font)[1]
        return lead + float(max(0, bbox[2] - pad))

    def textbbox(self, xy, text, font=None, *a, **kw):
        if not needs_shaping(text):
            return self._d.textbbox(xy, text, font=font, *a, **kw)
        prefix, rest = split_prefix(text)
        lead = self._d.textlength(prefix, font=font) if prefix else 0.0
        mask = _render_mask(rest, font)
        bbox = _ink_bbox(mask) or (0, 0, 0, 0)
        pad = _font_file(font)[1]
        x, y = xy[0] + lead, xy[1]
        return (xy[0] if prefix else x + bbox[0] - pad, y + bbox[1] - pad, x + bbox[2] - pad, y + bbox[3] - pad)

    # -- drawing ----------------------------------------------------------
    def text(self, xy, text, fill=None, font=None, *a, **kw):
        if not needs_shaping(text):
            return self._d.text(xy, text, fill=fill, font=font, *a, **kw)
        from PIL import Image
        prefix, rest = split_prefix(text)
        lead = 0.0
        if prefix:
            self._d.text(xy, prefix, fill=fill, font=font, *a, **kw)
            lead = self._d.textlength(prefix, font=font)
        mask = _render_mask(rest, font)
        pad = _font_file(font)[1]
        x, y = int(round(xy[0] + lead - pad)), int(round(xy[1] - pad))
        if fill is None:
            fill = (0, 0, 0)
        elif isinstance(fill, str):
            from PIL import ImageColor
            fill = ImageColor.getrgb(fill)
        elif isinstance(fill, int):
            fill = (fill, fill, fill)
        fill = tuple(fill)
        alpha = 255
        if len(fill) == 4:
            fill, alpha = fill[:3], fill[3]
        if alpha < 255:
            mask = mask.point(lambda v, s=alpha / 255: int(v * s))
        if self._img.mode == "RGBA":
            colour = Image.new("RGBA", mask.size, (*fill, 255))
        else:
            colour = Image.new(self._img.mode, mask.size, fill)
        self._img.paste(colour, (x, y), mask)
