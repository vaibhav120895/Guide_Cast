"""Render a GuideCast video from work/master.mp4 and a scene file.

    render.py <work> <scenes.py> --estimate          per-scene and total runtime, no rendering
    render.py <work> <scenes.py> --preview id [id..] stills to work/preview/
    render.py <work> <scenes.py> --guides            instructions.md, steps.vtt, captions.vtt,
                                                     timeline.json and the assembled voice track
    render.py <work> <scenes.py>                     full render -> work/render.mp4 (+ the guides)

Frames are drawn with Pillow and piped raw into ffmpeg's stdin (`-i pipe:0`;
not `-i -`, which ffmpeg 7+ maps to its `fd` protocol and the whitelist
rejects). Voice clips are read from work/vo/<id>.wav with work/vo/durations.json;
without them narration length is estimated from the word count.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

import common
from common import GuideCastError, PROTOCOL_FILE, PROTOCOL_FILE_PIPE, fmt_time
import scenefile
import textshape

W, H, FPS = 1920, 1080, 30
LEFT_W = int(W * 0.70)            # 1344
PANEL_X = LEFT_W                  # right panel starts here (576 wide)
FOOT_SCALE = 0.67                 # the footage is drawn at 67 % so overlays are drawn larger
FOOT_W, FOOT_H = int(W * FOOT_SCALE), int(H * FOOT_SCALE)   # 1286 x 723
FOOT_X, FOOT_Y = (LEFT_W - FOOT_W) // 2, (H - FOOT_H) // 2
WPS_BASE = 2.43                   # Ava at +0 %: words per second (2.8 at +15 %)
WPS_BY_LANG = {"en": WPS_BASE, "hi": 2.0}   # Swara at +0 %

# Fixed on-screen labels per language (everything else comes from the scene file).
UI_STRINGS = {
    "en": dict(step="STEP {n}", prompt="YOUR PROMPT", sped="Sped up {x}×"),
    "hi": dict(step="चरण {n}", prompt="आपका प्रॉम्प्ट", sped="{x}× तेज़"),
}


def ui(key: str, **kw) -> str:
    return UI_STRINGS.get(common.LANG, UI_STRINGS["en"])[key].format(**kw)


DEFAULT_COLORS = dict(dark="#00358e", primary="#0062ff", text="#03183c", soft="#edf4ff",
                      white="#ffffff", click="#ffc600", highlight="#6eefff")


# ================================================================ helpers ===
def hex_rgb(s: str) -> tuple[int, int, int]:
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        raise GuideCastError(f"bad colour {s!r} in BRAND")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def words(s: str | None) -> int:
    return len((s or "").split())


def wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(draw, xy, text, font, fill, max_w, line_h, align="left"):
    x, y = xy
    for ln in wrap(draw, text, font, max_w):
        if align == "center":
            tw = draw.textlength(ln, font=font)
            draw.text((x - tw / 2, y), ln, font=font, fill=fill)
        else:
            draw.text((x, y), ln, font=font, fill=fill)
        y += line_h
    return y


def wrapped_height(draw, text, font, max_w, line_h):
    return len(wrap(draw, text, font, max_w)) * line_h


def estimate_vo_seconds(text: str, rate: str, lang: str = "en") -> float:
    m = re.fullmatch(r"([+-]?)(\d{1,2})%", rate.strip())
    pct = int(m.group(2)) * (-1 if m.group(1) == "-" else 1) if m else 0
    wps = WPS_BY_LANG.get(lang, WPS_BASE) * (1 + pct / 100)
    n = words(text)
    return n / wps + 0.35 if n else 0.0


def spoken_to_written(text: str, mapping: dict) -> str:
    for k in sorted(mapping, key=len, reverse=True):
        text = re.sub(re.escape(k), mapping[k], text, flags=re.IGNORECASE)
    return text


# ================================================================ timeline ===
@dataclass
class Segment:
    src0: float
    src1: float
    out0: float      # output-relative start within the scene
    out1: float
    speed: float
    hold: float = 0.0  # seconds of last-frame hold at the end


@dataclass
class Bullet:
    text: str
    anchor_src: float | None
    appear: float = 0.0   # output time within the scene


@dataclass
class Planned:
    scene: dict
    id: str
    kind: str
    start: float = 0.0
    dur: float = 0.0
    vo_text: str = ""
    vo_dur: float = 0.0
    vo_measured: bool = False
    vo_at: float = 0.0
    segments: list = field(default_factory=list)
    bullets: list = field(default_factory=list)
    max_speed: float = 1.0
    footage_len: float = 0.0
    elements: list = field(default_factory=list)  # card element appear times
    step_key: tuple | None = None
    panel_bullets: list = field(default_factory=list)  # (text, appear_abs, is_new)
    panel_step: tuple | None = None

    def src_at(self, t: float) -> float:
        """Source time for an output time within the scene (clips)."""
        for sg in self.segments:
            if t < sg.out1 or sg is self.segments[-1]:
                play = sg.out1 - sg.out0 - sg.hold
                u = max(0.0, min(t - sg.out0, play))
                return min(sg.src1, sg.src0 + u * sg.speed)
        return self.segments[-1].src1 if self.segments else 0.0

    def out_at(self, s: float) -> float:
        """Output time within the scene for a source time (inverse of src_at)."""
        for sg in self.segments:
            if s <= sg.src1 or sg is self.segments[-1]:
                s2 = max(sg.src0, min(s, sg.src1))
                return sg.out0 + (s2 - sg.src0) / sg.speed
        return 0.0

    def speed_at(self, t: float) -> float:
        for sg in self.segments:
            if t < sg.out1 or sg is self.segments[-1]:
                return 1.0 if t >= sg.out1 - sg.hold else sg.speed
        return 1.0


def card_words(sc: dict) -> int:
    n = 0
    for k, v in sc.items():
        if k in ("id", "kind", "card", "vo"):
            continue
        if isinstance(v, str):
            n += words(v)
        elif isinstance(v, (list, tuple)):
            for it in v:
                if isinstance(it, (list, tuple)):
                    n += sum(words(x) for x in it if isinstance(x, str))
                elif isinstance(it, str):
                    n += words(it)
    return n


def plan(env: dict, work: Path) -> list[Planned]:
    pace = env["PACE"]
    rate = env["RATE"]
    durs = {}
    dpath = work / "vo" / "durations.json"
    if dpath.exists():
        durs = json.loads(dpath.read_text(encoding="utf-8-sig"))
    out: list[Planned] = []
    t = 0.0
    panel_step = None
    panel_bullets: list = []
    for sc in env["SCENES"]:
        p = Planned(scene=sc, id=sc["id"], kind=sc["kind"], start=t)
        p.vo_text = " ".join((sc.get("vo") or "").split())
        if p.vo_text:
            if sc["id"] in durs:
                p.vo_dur, p.vo_measured = float(durs[sc["id"]]), True
            else:
                p.vo_dur = estimate_vo_seconds(p.vo_text, rate, env.get("LANG", "en"))
        p.vo_at = pace["lead"] * 0.5
        if sc["kind"] == "card":
            items = sc.get("items") or []
            n_items = len(items)
            base = max(pace["card_min"], card_words(sc) / pace["card_wps"] + 1.0)
            p.elements = [pace["lead"] + 0.9 * i for i in range(n_items)]
            last = p.elements[-1] if p.elements else pace["lead"]
            p.dur = max(base, last + 2.0, p.vo_at + p.vo_dur + 0.6)
            # 'section' cards reset the step panel
            if sc.get("card") in ("section", "title"):
                panel_step, panel_bullets = None, []
            p.panel_step = None
        else:
            t0, t1 = float(sc["src"][0]), float(sc["src"][1])
            p.footage_len = t1 - t0
            step = sc.get("step")
            if step is not None:
                key = (step[0], step[1], step[2] if len(step) > 2 else None)
                if key != panel_step:
                    panel_step, panel_bullets = key, []
            raw = sc.get("bullets") or []
            bl: list[Bullet] = []
            for b in raw:
                if isinstance(b, str):
                    bl.append(Bullet(b, None))
                else:
                    bl.append(Bullet(b[0], float(b[1]) if len(b) > 1 and b[1] is not None else None))
            # anchors: fill missing ones evenly
            n = len(bl)
            for i, b in enumerate(bl):
                if b.anchor_src is None:
                    b.anchor_src = t0 + (t1 - t0) * (i + 0.5) / n if n else t0
                b.anchor_src = max(t0, min(t1, b.anchor_src))
            bl.sort(key=lambda b: b.anchor_src)
            # segments between anchors
            bounds = [t0] + [b.anchor_src for b in bl] + [t1]
            reads = [pace["lead"]] + [max(pace["bullet_min"], words(b.text) / pace["read_wps"] + pace["bullet_pad"])
                                      for b in bl]
            segs: list[Segment] = []
            cur = 0.0
            for i in range(len(bounds) - 1):
                s0, s1 = bounds[i], bounds[i + 1]
                L = max(0.0, s1 - s0)
                R = reads[i]
                if i == len(bounds) - 2:
                    R = max(R, 0.6)  # the last segment keeps at least a short tail
                if L >= R and L > 0:
                    speed = min(pace["max_speed"], L / R)
                    o = L / speed
                    hold = 0.0
                else:
                    speed = 1.0
                    o = R
                    hold = R - L
                segs.append(Segment(s0, s1, cur, cur + o, speed, hold))
                cur += o
            total = cur
            need = p.vo_at + p.vo_dur + 0.5
            if total < need and segs:
                k = need / total
                cur = 0.0
                for sg in segs:
                    o = (sg.out1 - sg.out0) * k
                    L = sg.src1 - sg.src0
                    if L >= o and L > 0:
                        sg.speed, sg.hold = L / o, 0.0
                    else:
                        sg.speed, sg.hold = 1.0, o - L
                    sg.out0, sg.out1 = cur, cur + o
                    cur += o
                total = cur
            p.segments = segs
            p.max_speed = max((sg.speed for sg in segs), default=1.0)
            for i, b in enumerate(bl):
                b.appear = segs[i + 1].out0 if i + 1 < len(segs) else 0.0
            p.bullets = bl
            p.dur = total
            p.step_key = panel_step
            p.panel_step = panel_step
            prior = list(panel_bullets)
            p.panel_bullets = [(b.text, None, False) for b in prior] + [(b.text, b.appear, True) for b in bl]
            panel_bullets = prior + bl
        # frame-align durations
        p.dur = math.ceil(p.dur * FPS) / FPS
        t += p.dur
        out.append(p)
    return out


# =================================================================== brand ===
class Brand:
    def __init__(self, env: dict):
        b = env.get("BRAND") or {}
        colors = dict(DEFAULT_COLORS)
        colors.update(b.get("colors") or {})
        self.c = {k: hex_rgb(v) for k, v in colors.items()}
        fonts = b.get("fonts") or {}
        self.display_override = fonts.get("display")
        self.body_override = fonts.get("body")

    def display(self, size, bold=True):
        return common.load_font("display", size, bold, self.display_override)

    def body(self, size, bold=False):
        return common.load_font("body", size, bold, self.body_override)


# ================================================================ drawing ===
class Renderer:
    def __init__(self, env: dict, planned: list[Planned], work: Path):
        from PIL import Image, ImageDraw, ImageFilter
        self.Image, self.ImageDraw, self.ImageFilter = Image, ImageDraw, ImageFilter
        self.env, self.planned, self.work = env, planned, work
        self.brand = Brand(env)
        self.total = sum(p.dur for p in planned)
        self._panel_cache: dict = {}
        self._card_cache: dict = {}
        self._spot_cache: dict = {}

    # ---------------------------------------------------------- panel ---
    def panel(self, p: Planned, t: float):
        """Right-hand instruction panel for clip scene p at scene time t (cached)."""
        c = self.brand.c
        step = p.panel_step
        vis = []
        for text, appear, is_new in p.panel_bullets:
            if appear is None:
                vis.append((text, 1.0))
            elif t >= appear:
                vis.append((text, ease_out((t - appear) / 0.4)))
        key = (p.id, step, tuple((tx, round(a * 8) / 8) for tx, a in vis))
        if key in self._panel_cache:
            return self._panel_cache[key]
        img = self.Image.new("RGB", (W - PANEL_X, H), c["white"])
        d = textshape.Draw(img)
        x0, y = 44, 96
        maxw = W - PANEL_X - 2 * x0
        if step:
            n, title, eyebrow = step
            eb = eyebrow or ui("step", n=n)
            d.text((x0, y), eb.upper(), font=self.brand.body(22, True), fill=c["primary"])
            y += 40
            y = draw_wrapped(d, (x0, y), title, self.brand.display(40), c["text"], maxw, 48)
            y += 14
            d.line([x0, y, x0 + 64, y], fill=c["primary"], width=4)
            y += 34
        font = self.brand.body(26)
        n_vis = len(vis)
        for i, (text, a) in enumerate(vis):
            age = n_vis - 1 - i
            col = c["text"] if age == 0 else mix(c["text"], c["white"], min(0.72, 0.42 + 0.15 * age))
            if age == 0 and a < 1:
                col = mix(c["white"], col, a)
            marker = c["primary"] if age == 0 else mix(c["primary"], c["white"], 0.6)
            dy = int((1 - a) * 14)
            yy = y + dy
            lines = wrap(d, text, font, maxw - 36)
            if age == 0:
                hgt = len(lines) * 36 + 16
                d.rounded_rectangle([x0 - 16, yy - 8, W - PANEL_X - x0 + 16, yy + hgt - 8], 10,
                                    fill=mix(c["white"], c["soft"], a))
            d.ellipse([x0, yy + 10, x0 + 12, yy + 22], fill=marker)
            for ln in lines:
                d.text((x0 + 30, yy), ln, font=font, fill=col)
                yy += 36
            y = yy + 22
        # progress bar along the bottom of the panel
        frac = (p.start + t) / self.total if self.total else 0
        d.rectangle([0, H - 6, W - PANEL_X, H], fill=mix(c["white"], c["soft"], 1.0))
        d.rectangle([0, H - 6, int((W - PANEL_X) * frac), H], fill=c["primary"])
        self._panel_cache[key] = img
        if len(self._panel_cache) > 64:
            self._panel_cache.pop(next(iter(self._panel_cache)))
        return img

    # ------------------------------------------------------------ clip ---
    def zoom_state(self, p: Planned, t: float):
        kfs = [(p.out_at(float(z[0])), float(z[1]), float(z[2]), float(z[3])) for z in p.scene.get("zoom", [])]
        kfs.sort()
        state = (W / 2, H / 2, 1.0)
        prev_t = -1e9
        for kt, cx, cy, z in kfs:
            ease_len = min(0.9, max(0.05, kt - prev_t))
            if t >= kt:
                state = (cx, cy, z)
            elif t > kt - ease_len:
                u = ease((t - (kt - ease_len)) / ease_len)
                state = (state[0] + (cx - state[0]) * u, state[1] + (cy - state[1]) * u,
                         state[2] + (z - state[2]) * u)
                break
            else:
                break
            prev_t = kt
        cx, cy, z = state
        z = max(1.0, z)
        cw, ch = W / z, H / z
        x0 = max(0.0, min(W - cw, cx - cw / 2))
        y0 = max(0.0, min(H - ch, cy - ch / 2))
        return x0, y0, cw, ch

    def to_canvas(self, box, x, y):
        x0, y0, cw, ch = box
        return FOOT_X + (x - x0) / cw * FOOT_W, FOOT_Y + (y - y0) / ch * FOOT_H

    def spot_overlay(self, rect_c, label):
        key = (tuple(int(v) for v in rect_c), label)
        if key in self._spot_cache:
            return self._spot_cache[key]
        c = self.brand.c
        ov = self.Image.new("RGBA", (FOOT_W, FOOT_H), (*c["text"], 150))
        d = textshape.Draw(ov)
        x0, y0, x1, y1 = [v - off for v, off in zip(rect_c, (FOOT_X, FOOT_Y, FOOT_X, FOOT_Y))]
        x0, y0 = max(0, x0 - 8), max(0, y0 - 8)
        x1, y1 = min(FOOT_W, x1 + 8), min(FOOT_H, y1 + 8)
        d.rounded_rectangle([x0, y0, x1, y1], 10, fill=(0, 0, 0, 0))
        d.rounded_rectangle([x0, y0, x1, y1], 10, outline=(*c["primary"], 255), width=5)
        if label:
            font = self.brand.body(30, True)
            tw = d.textlength(label, font=font)
            pw, ph = tw + 40, 54
            lx = max(8, min(FOOT_W - pw - 8, (x0 + x1) / 2 - pw / 2))
            ly = y0 - ph - 14 if y0 - ph - 14 > 8 else y1 + 14
            d.rounded_rectangle([lx, ly, lx + pw, ly + ph], 12, fill=(*c["dark"], 255))
            d.text((lx + 20, ly + 9), label, font=font, fill=c["white"])
        self._spot_cache[key] = ov
        return ov

    def draw_clip(self, p: Planned, t: float, frame):
        """Compose the full 1920x1080 frame for clip scene p at scene time t."""
        c = self.brand.c
        img = self.Image.new("RGB", (W, H), c["soft"])
        box = self.zoom_state(p, t)
        x0, y0, cw, ch = box
        foot = frame.resize((FOOT_W, FOOT_H), self.Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        src_t = p.src_at(t)
        # spotlights
        for sp in p.scene.get("spots", []):
            ta, tb = p.out_at(float(sp["t"][0])), p.out_at(float(sp["t"][1]))
            if ta <= t <= tb:
                r = sp["rect"]
                ax, ay = self.to_canvas(box, r[0], r[1])
                bx, by = self.to_canvas(box, r[2], r[3])
                ov = self.spot_overlay((ax, ay, bx, by), sp.get("label", ""))
                fade = min(1.0, (t - ta) / 0.3, (tb - t) / 0.3 + 0.01)
                if fade < 1:
                    ov = ov.copy()
                    ov.putalpha(ov.getchannel("A").point(lambda v: int(v * max(0.0, fade))))
                foot = self.Image.alpha_composite(foot.convert("RGBA"), ov).convert("RGB")
        d = textshape.Draw(foot)
        # click ripples
        for (xy, ct) in p.scene.get("clicks", []):
            tc = p.out_at(float(ct))
            u = (t - tc) / 0.7
            if 0 <= u <= 1:
                px, py = self.to_canvas(box, xy[0], xy[1])
                px, py = px - FOOT_X, py - FOOT_Y
                rad = 12 + 52 * ease_out(u)
                col = mix(c["click"], c["soft"], u * 0.8)
                d.ellipse([px - rad, py - rad, px + rad, py + rad], outline=col, width=max(2, int(7 * (1 - u))))
                d.ellipse([px - 9, py - 9, px + 9, py + 9], fill=c["click"])
        # prompt card
        pr = p.scene.get("prompt")
        if pr:
            text, ta, tb = pr[0], p.out_at(float(pr[1])), p.out_at(float(pr[2]))
            if ta - 0.3 <= t <= tb + 1.2:
                font = self.brand.body(34)
                lines = wrap(d, text, font, FOOT_W - 200)
                ph = 70 + 44 * len(lines)
                cy = FOOT_H - ph - 30
                a = min(1.0, (t - (ta - 0.3)) / 0.3, (tb + 1.2 - t) / 0.4)
                ov = self.Image.new("RGBA", (FOOT_W, FOOT_H), (0, 0, 0, 0))
                od = textshape.Draw(ov)
                od.rounded_rectangle([60, cy, FOOT_W - 60, cy + ph], 16, fill=(*c["dark"], int(235 * max(0, a))))
                od.text((90, cy + 16), ui("prompt"), font=self.brand.body(22, True), fill=(*c["highlight"], int(255 * max(0, a))))
                prog = ease((t - ta) / max(0.1, tb - ta)) if tb > ta else 1.0
                shown = text[: int(len(text) * prog)] if t < tb else text
                yy = cy + 52
                for ln in wrap(od, shown, font, FOOT_W - 200):
                    od.text((90, yy), ln, font=font, fill=(*c["white"], int(255 * max(0, a))))
                    yy += 44
                foot = self.Image.alpha_composite(foot.convert("RGBA"), ov).convert("RGB")
                d = textshape.Draw(foot)
        # speed badge
        sp = p.speed_at(t)
        if sp >= 1.2:
            font = self.brand.body(26, True)
            label = ui("sped", x=f"{sp:.1f}" if sp < 9.95 else f"{sp:.0f}")
            tw = d.textlength(label, font=font)
            d.rounded_rectangle([FOOT_W - tw - 56, 20, FOOT_W - 20, 66], 12, fill=c["dark"])
            d.text((FOOT_W - tw - 38, 29), label, font=font, fill=c["white"])
        # frame with soft shadow
        shadow = self.Image.new("RGB", (FOOT_W + 40, FOOT_H + 40), c["soft"])
        sd = textshape.Draw(shadow)
        sd.rounded_rectangle([14, 18, FOOT_W + 26, FOOT_H + 30], 18, fill=mix(c["soft"], c["text"], 0.18))
        shadow = shadow.filter(self.ImageFilter.GaussianBlur(10))
        img.paste(shadow, (FOOT_X - 20, FOOT_Y - 20))
        mask = self.Image.new("L", (FOOT_W, FOOT_H), 0)
        textshape.Draw(mask).rounded_rectangle([0, 0, FOOT_W - 1, FOOT_H - 1], 14, fill=255)
        img.paste(foot, (FOOT_X, FOOT_Y), mask)
        img.paste(self.panel(p, t), (PANEL_X, 0))
        return img

    # ------------------------------------------------------------ cards ---
    def draw_card(self, p: Planned, t: float):
        sc = p.scene
        n_vis = sum(1 for a in p.elements if t >= a)
        anim = 1.0
        if n_vis and t - p.elements[n_vis - 1] < 0.4:
            anim = round(ease_out((t - p.elements[n_vis - 1]) / 0.4) * 8) / 8
        intro = round(min(1.0, t / 0.5) * 8) / 8
        key = (p.id, n_vis, anim, intro)
        if key in self._card_cache:
            return self._card_cache[key]
        c = self.brand.c
        kind = sc["card"]
        Image, ImageDraw = self.Image, self.ImageDraw
        if kind in ("title", "recap", "outro"):
            bg, fg, eyebrow_col, sub = c["dark"], c["white"], c["highlight"], mix(c["white"], c["dark"], 0.25)
        elif kind == "section":
            bg, fg, eyebrow_col, sub = c["primary"], c["white"], c["highlight"], mix(c["white"], c["primary"], 0.2)
        else:
            bg, fg, eyebrow_col, sub = c["soft"], c["text"], c["primary"], mix(c["text"], c["soft"], 0.3)
        img = Image.new("RGB", (W, H), bg)
        d = textshape.Draw(img)
        fg_i = mix(bg, fg, intro)
        margin = 150
        maxw = W - 2 * margin

        def eyebrow(y, text, col=eyebrow_col):
            if text:
                d.text((margin, y), text.upper(), font=self.brand.body(28, True), fill=mix(bg, col, intro))
                return y + 58
            return y

        if kind == "title":
            y = 300
            y = eyebrow(y, sc.get("eyebrow"))
            y = draw_wrapped(d, (margin, y), sc.get("title", ""), self.brand.display(96), fg_i, maxw, 110)
            y += 30
            draw_wrapped(d, (margin, y), sc.get("subtitle", ""), self.brand.body(40), mix(bg, sub, intro), maxw, 52)
            d.rectangle([margin, 240, margin + 90, 248], fill=mix(bg, c["primary"], intro))
        elif kind == "value":
            y = 120
            y = eyebrow(y, sc.get("eyebrow"))
            y = draw_wrapped(d, (margin, y), sc.get("headline", ""), self.brand.display(64), fg_i, maxw, 76)
            items = sc.get("items") or []
            n = max(1, len(items))
            gap = 40
            cw = (maxw - gap * (n - 1)) / n
            top = max(y + 60, 430)
            box_h = 130 + 20 + max((wrapped_height(d, it[0], self.brand.body(34, True), cw - 72, 42)
                                     + wrapped_height(d, it[1] if len(it) > 1 else "", self.brand.body(27), cw - 72, 38)
                                     for it in items), default=120) + 40
            for i, it in enumerate(items):
                if i >= n_vis:
                    break
                a = anim if i == n_vis - 1 else 1.0
                x = margin + i * (cw + gap)
                yy = top + int((1 - a) * 30)
                d.rounded_rectangle([x, yy, x + cw, yy + box_h], 22, fill=mix(bg, c["white"], a))
                d.ellipse([x + 36, yy + 36, x + 96, yy + 96], fill=mix(c["white"], c["primary"], a))
                d.text((x + 55, yy + 46), str(i + 1), font=self.brand.body(34, True), fill=c["white"])
                ty = draw_wrapped(d, (x + 36, yy + 130), it[0], self.brand.body(34, True), mix(c["white"], c["text"], a), cw - 72, 42)
                draw_wrapped(d, (x + 36, ty + 16), it[1] if len(it) > 1 else "", self.brand.body(27), mix(c["white"], sub, a), cw - 72, 38)
        elif kind == "note":
            y = 200
            y = eyebrow(y, sc.get("eyebrow"))
            badge = sc.get("badge")
            if badge:
                f = self.brand.body(26, True)
                tw = d.textlength(badge.upper(), font=f)
                d.rounded_rectangle([margin, y, margin + tw + 44, y + 54], 14, fill=mix(bg, c["dark"], intro))
                d.text((margin + 22, y + 11), badge.upper(), font=f, fill=mix(c["dark"], c["white"], intro))
                y += 94
            y = draw_wrapped(d, (margin, y), sc.get("headline", ""), self.brand.display(64), fg_i, maxw, 76)
            y += 34
            draw_wrapped(d, (margin, y), sc.get("body", ""), self.brand.body(36), mix(bg, sub, intro), maxw - 200, 50)
        elif kind == "section":
            y = 300
            done = sc.get("done")
            if done:
                f = self.brand.body(30, True)
                tw = d.textlength(done, font=f)
                d.rounded_rectangle([margin, y, margin + tw + 90, y + 58], 16, fill=mix(bg, c["dark"], intro))
                tick = mix(c["dark"], c["highlight"], intro)
                d.line([margin + 24, y + 30, margin + 36, y + 42, margin + 58, y + 17], fill=tick, width=5, joint="curve")
                d.text((margin + 72, y + 12), done, font=f, fill=mix(c["dark"], c["white"], intro))
                y += 110
            y = eyebrow(y, sc.get("eyebrow"))
            y = draw_wrapped(d, (margin, y), sc.get("title", ""), self.brand.display(84), fg_i, maxw, 96)
            y += 26
            draw_wrapped(d, (margin, y), sc.get("subtitle", ""), self.brand.body(38), mix(bg, sub, intro), maxw, 50)
        elif kind == "recap":
            y = 110
            y = eyebrow(y, sc.get("eyebrow"))
            y = draw_wrapped(d, (margin, y), sc.get("headline", ""), self.brand.display(64), fg_i, maxw, 76)
            items = sc.get("items") or []
            n = len(items)
            per_row = 3 if n <= 3 else math.ceil(n / math.ceil(n / 3))
            gap = 36
            cw = (maxw - gap * (per_row - 1)) / per_row
            rows = math.ceil(n / per_row) if n else 1
            top = max(y + 50, 400)
            fsz = 1.0 if per_row <= 3 else 0.8
            content_h = max((72 + wrapped_height(d, it[1] if len(it) > 1 else "", self.brand.display(int(36 * fsz)), cw - 64, int(44 * fsz))
                             + 14 + wrapped_height(d, it[2] if len(it) > 2 else "", self.brand.body(int(26 * fsz)), cw - 64, int(36 * fsz))
                             for it in items), default=200) + 40
            ch_ = min(content_h, (H - top - 80 - gap * (rows - 1)) / rows)
            for i, it in enumerate(items):
                if i >= n_vis:
                    break
                a = anim if i == n_vis - 1 else 1.0
                r, col_ = divmod(i, per_row)
                x = margin + col_ * (cw + gap)
                yy = top + r * (ch_ + gap) + int((1 - a) * 30)
                panel_bg = mix(bg, mix(c["dark"], c["white"], 0.1), a)
                d.rounded_rectangle([x, yy, x + cw, yy + ch_], 20, fill=panel_bg)
                d.text((x + 32, yy + 30), (it[0] or "").upper(), font=self.brand.body(int(22 * fsz), True), fill=mix(panel_bg, c["highlight"], a))
                ty = draw_wrapped(d, (x + 32, yy + 72), it[1] if len(it) > 1 else "", self.brand.display(int(36 * fsz)), mix(panel_bg, c["white"], a), cw - 64, int(44 * fsz))
                draw_wrapped(d, (x + 32, ty + 14), it[2] if len(it) > 2 else "", self.brand.body(int(26 * fsz)), mix(panel_bg, sub, a), cw - 64, int(36 * fsz))
        elif kind == "outro":
            y = 300
            y = draw_wrapped(d, (margin, y), sc.get("headline", ""), self.brand.display(84), fg_i, maxw, 96)
            y += 24
            y = draw_wrapped(d, (margin, y), sc.get("subtitle", ""), self.brand.body(38), mix(bg, sub, intro), maxw, 50)
            y += 50
            cta = sc.get("cta")
            if cta:
                f = self.brand.body(34, True)
                tw = d.textlength(cta, font=f)
                d.rounded_rectangle([margin, y, margin + tw + 72, y + 84], 20, fill=mix(bg, c["primary"], intro))
                d.text((margin + 36, y + 22), cta, font=f, fill=mix(c["primary"], c["white"], intro))
                y += 130
            contact = sc.get("contact")
            if contact:
                d.text((margin, y), contact, font=self.brand.body(32), fill=mix(bg, c["highlight"], intro))
        self._card_cache[key] = img
        if len(self._card_cache) > 48:
            self._card_cache.pop(next(iter(self._card_cache)))
        return img


# ============================================================ frame reader ===
class MasterReader:
    """Sequential raw-frame reader over a time range of work/master.mp4."""

    def __init__(self, master: Path, t0: float, t1: float, fps: float):
        self.fps = fps
        self.t0 = t0
        self.idx = -1
        self.last = None
        self.size = W * H * 3
        cmd = [common.ffmpeg(quiet=True), "-hide_banner", "-loglevel", "error", "-ss", f"{t0:.3f}",
               *PROTOCOL_FILE, "-i", str(master), "-t", f"{max(0.05, t1 - t0) + 0.5:.3f}",
               "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def frame_at(self, src_t: float):
        from PIL import Image
        want = int(math.floor((src_t - self.t0) * self.fps + 1e-6))
        while self.idx < want:
            buf = self.proc.stdout.read(self.size)
            if len(buf) < self.size:
                break
            self.idx += 1
            self.last = Image.frombytes("RGB", (W, H), buf)
        if self.last is None:
            raise GuideCastError("could not decode frames from master.mp4 (see the ffmpeg error above)")
        return self.last

    def close(self):
        try:
            self.proc.stdout.close()
            self.proc.kill()
        except Exception:  # noqa: BLE001
            pass


# ================================================================= guides ===
def write_guides(env: dict, planned: list[Planned], work: Path, title_hint: str = "") -> None:
    mapping = env.get("SPOKEN_TO_WRITTEN") or {}
    # captions.vtt from narration
    cues = []
    for p in planned:
        if not p.vo_text:
            continue
        start = p.start + p.vo_at
        end = min(p.start + p.dur, start + max(1.0, p.vo_dur))
        text = spoken_to_written(p.vo_text, mapping)
        parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if len(parts) <= 1:
            parts = [text]
        total_chars = sum(len(s) for s in parts) or 1
        t = start
        for s in parts:
            d = (end - start) * len(s) / total_chars
            cues.append((t, t + d, s))
            t += d
    vtt_head = "WEBVTT\n" + (f"Language: {env['LANG']}\n" if env.get("LANG", "en") != "en" else "") + "\n"
    with open(work / "captions.vtt", "w", encoding="utf-8") as fh:
        fh.write(vtt_head)
        for a, b, s in cues:
            fh.write(f"{fmt_time(a, True)} --> {fmt_time(b, True)}\n{s}\n\n")
    # steps.vtt from bullets
    with open(work / "steps.vtt", "w", encoding="utf-8") as fh:
        fh.write(vtt_head)
        for i, p in enumerate(planned):
            if p.kind != "clip":
                continue
            new = [b for b in p.bullets]
            for j, b in enumerate(new):
                a = p.start + b.appear
                b_end = p.start + (new[j + 1].appear if j + 1 < len(new) else p.dur)
                prefix = f"Step {p.panel_step[0]}: " if p.panel_step else ""
                fh.write(f"{fmt_time(a, True)} --> {fmt_time(b_end, True)}\n{prefix}{b.text}\n\n")
    # instructions.md
    lines = []
    title = title_hint
    for p in planned:
        if p.kind == "card" and p.scene["card"] == "title":
            title = p.scene.get("title") or title
            break
    lines.append(f"# {title or 'Instructions'}\n")
    last_step = None
    for p in planned:
        sc = p.scene
        at = f"(video {fmt_time(p.start)})"
        if p.kind == "card":
            k = sc["card"]
            if k == "title" and sc.get("subtitle"):
                lines.append(f"_{sc['subtitle']}_\n")
            elif k == "value":
                lines.append(f"## {sc.get('headline', 'Why it matters')}\n")
                for i, it in enumerate(sc.get("items") or [], 1):
                    lines.append(f"{i}. **{it[0]}** — {it[1] if len(it) > 1 else ''}")
                lines.append("")
            elif k == "note":
                lines.append(f"> **{sc.get('badge', 'Note').upper()}: {sc.get('headline', '')}** {sc.get('body', '')}\n")
            elif k == "section":
                lines.append(f"\n---\n\n## {sc.get('title', '')}\n")
                if sc.get("subtitle"):
                    lines.append(f"_{sc['subtitle']}_\n")
            elif k == "recap":
                lines.append(f"\n## {sc.get('headline', 'Recap')}\n")
                for it in sc.get("items") or []:
                    lines.append(f"- **{it[1] if len(it) > 1 else it[0]}** — {it[2] if len(it) > 2 else ''}")
                lines.append("")
            elif k == "outro":
                lines.append(f"\n---\n\n**{sc.get('headline', '')}** {sc.get('subtitle', '')}\n")
                if sc.get("cta"):
                    lines.append(f"{sc['cta']}  ")
                if sc.get("contact"):
                    lines.append(f"{sc['contact']}\n")
        else:
            if p.panel_step and p.panel_step != last_step:
                n, t_, _ = p.panel_step
                lines.append(f"\n### Step {n} — {t_} {at}\n")
                last_step = p.panel_step
            for b in p.bullets:
                lines.append(f"- {b.text}")
    (work / "instructions.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    # timeline.json
    tl = []
    for p in planned:
        tl.append(dict(id=p.id, kind=p.kind, start=round(p.start, 3), end=round(p.start + p.dur, 3),
                       duration=round(p.dur, 3), vo_seconds=round(p.vo_dur, 3), vo_measured=p.vo_measured,
                       vo_start=round(p.start + p.vo_at, 3) if p.vo_text else None,
                       footage_seconds=round(p.footage_len, 3), max_speed=round(p.max_speed, 2),
                       step=list(p.panel_step) if p.panel_step else None,
                       bullets=[dict(text=b.text, appear=round(p.start + b.appear, 3)) for b in p.bullets],
                       segments=[dict(src=[round(s.src0, 3), round(s.src1, 3)], out=[round(p.start + s.out0, 3), round(p.start + s.out1, 3)],
                                      speed=round(s.speed, 3), hold=round(s.hold, 3)) for s in p.segments]))
    (work / "timeline.json").write_text(json.dumps(dict(total=round(sum(p.dur for p in planned), 3), fps=FPS, scenes=tl), indent=1),
                                        encoding="utf-8")


def assemble_voice(planned: list[Planned], work: Path) -> Path | None:
    """Place work/vo/<id>.wav clips on a silent track -> work/voice.wav (48 kHz mono)."""
    vo_dir = work / "vo"
    have = [p for p in planned if p.vo_text and (vo_dir / f"{p.id}.wav").exists()]
    missing = [p.id for p in planned if p.vo_text and not (vo_dir / f"{p.id}.wav").exists()]
    if missing:
        print(f"voice: {len(missing)} scene(s) without a clip yet: {', '.join(missing)}")
    if not have:
        print("voice: no clips in work/vo yet; run tts.py first (the video renders without voice).")
        return None
    total = sum(p.dur for p in planned)
    SR = 48000
    import array
    track = array.array("h", bytes(2 * int(total * SR) + 2))
    ff = common.ffmpeg(quiet=True)
    for p in have:
        src = vo_dir / f"{p.id}.wav"
        proc = subprocess.run([ff, "-hide_banner", "-loglevel", "error", *PROTOCOL_FILE, "-i", str(src),
                               "-ac", "1", "-ar", str(SR), "-f", "s16le", "pipe:1"], capture_output=True, check=False)
        if proc.returncode != 0:
            raise GuideCastError(f"could not decode {src}: {proc.stderr.decode(errors='replace')[-300:]}")
        clip = array.array("h", proc.stdout)
        off = int((p.start + p.vo_at) * SR)
        n = min(len(clip), len(track) - off)
        if n > 0:
            track[off:off + n] = clip[:n]
    out = work / "voice.wav"
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(track.tobytes())
    print(f"voice: assembled {len(have)} clip(s) -> {out}")
    return out


# ================================================================== modes ===
def print_estimate(env: dict, planned: list[Planned], work: Path) -> None:
    total = sum(p.dur for p in planned)
    foot = sum(p.footage_len for p in planned)
    raw = 0.0
    pj = work / "probe.json"
    if pj.exists():
        try:
            raw = float(json.loads(pj.read_text(encoding="utf-8-sig")).get("duration", 0))
        except (ValueError, OSError):
            raw = 0.0
    print(f"{'id':<10}{'kind':<13}{'footage':>8}{'output':>8}{'speed':>7}{'vo s':>7}  note")
    for p in planned:
        note = ""
        if p.vo_text:
            note += ("measured" if p.vo_measured else "estimated") + " vo"
        if p.kind == "clip":
            holds = sum(s.hold for s in p.segments)
            if holds > 0.3:
                note += f", holds {holds:.1f}s"
            if p.vo_at + p.vo_dur + 0.5 > sum((s.out1 - s.out0) for s in p.segments) - 0.01 and p.vo_text:
                note += " (narration-bound)"
        print(f"{p.id:<10}{p.kind + ('/' + p.scene['card'] if p.kind == 'card' else ''):<13}"
              f"{(fmt_time(p.footage_len) if p.kind == 'clip' else '-'):>8}{fmt_time(p.dur):>8}"
              f"{(f'{p.max_speed:.1f}x' if p.kind == 'clip' else '-'):>7}{(f'{p.vo_dur:.1f}' if p.vo_text else '-'):>7}  {note}")
    print(f"\nTOTAL {fmt_time(total)} ({total:.1f} s); {fmt_time(foot)} of footage used in "
          f"{sum(1 for p in planned if p.kind == 'clip')} clips, {sum(1 for p in planned if p.kind == 'card')} cards.")
    if raw:
        print(f"raw recording {fmt_time(raw)}: the video is {total / raw * 100:.0f} % of its length "
              "(target 25-35 % unless the user asked otherwise).")
    unmeasured = [p.id for p in planned if p.vo_text and not p.vo_measured]
    if unmeasured:
        print(f"narration lengths are estimates for {len(unmeasured)} scene(s); run tts.py for exact timing.")


def render_frames(env: dict, planned: list[Planned], work: Path, ids: list[str] | None = None,
                  preview: bool = False):
    """Yield (abs_index, PIL image) for the whole video, or stills for `ids` when preview."""
    r = Renderer(env, planned, work)
    master = work / "master.mp4"
    fps = FPS
    if any(p.kind == "clip" for p in planned):
        if not master.exists():
            raise GuideCastError(f"{master} not found; run prep.py --crop first")
        fps = common.probe(str(master))["fps"] or FPS
    for p in planned:
        if ids is not None and p.id not in ids:
            continue
        n = int(round(p.dur * FPS))
        if preview:
            ts = sorted({min(n - 1, max(0, int(p.dur * f * FPS))) for f in (0.3, 0.65, 0.97)})
        else:
            ts = range(n)
        reader = None
        if p.kind == "clip":
            reader = MasterReader(master, p.segments[0].src0, p.segments[-1].src1, fps)
        try:
            for k in ts:
                t = k / FPS
                if p.kind == "card":
                    img = r.draw_card(p, t)
                else:
                    img = r.draw_clip(p, t, reader.frame_at(p.src_at(t)))
                yield p, k, img
        finally:
            if reader:
                reader.close()


def do_preview(env, planned, work, ids):
    known = {p.id for p in planned}
    bad = [i for i in ids if i not in known]
    if bad:
        raise GuideCastError(f"unknown scene id(s): {', '.join(bad)}")
    out = work / "preview"
    out.mkdir(parents=True, exist_ok=True)
    for p, k, img in render_frames(env, planned, work, ids, preview=True):
        f = out / f"{p.id}-{k / FPS:05.2f}s.png"
        img.save(f)
        print("wrote", f)


def do_render(env, planned, work):
    total_frames = sum(int(round(p.dur * FPS)) for p in planned)
    out = work / "render.mp4"
    ff = common.ffmpeg()
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", *PROTOCOL_FILE_PIPE,
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
           "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    t_start = time.time()
    done = 0
    last_report = 0.0
    try:
        for p, k, img in render_frames(env, planned, work):
            proc.stdin.write(img.tobytes())
            done += 1
            if time.time() - last_report > 5:
                el = time.time() - t_start
                rate = done / el if el else 0
                eta = (total_frames - done) / rate if rate else 0
                print(f"frame {done}/{total_frames} ({done / total_frames * 100:.0f} %), scene {p.id}, "
                      f"{rate:.1f} fps, ETA {fmt_time(eta)}", flush=True)
                last_report = time.time()
    except BrokenPipeError:
        pass
    proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace")
    proc.wait()
    if proc.returncode != 0:
        raise GuideCastError(f"ffmpeg failed while encoding:\n{err[-800:]}")
    el = time.time() - t_start
    print(f"rendered {done} frames in {fmt_time(el)} ({el / (done / FPS):.1f} s per video second) -> {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render a GuideCast video.")
    ap.add_argument("work")
    ap.add_argument("scenes")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--estimate", action="store_true")
    g.add_argument("--preview", nargs="+", metavar="ID")
    g.add_argument("--guides", action="store_true")
    a = ap.parse_args(argv)
    work = Path(a.work)
    try:
        env = scenefile.load(a.scenes)
        common.set_lang(env["LANG"])
        textshape.configure(work / "_text")
        planned = plan(env, work)
        if a.estimate:
            print_estimate(env, planned, work)
            return 0
        if a.preview:
            do_preview(env, planned, work, a.preview)
            return 0
        write_guides(env, planned, work)
        print(f"wrote {work / 'instructions.md'}, steps.vtt, captions.vtt, timeline.json")
        assemble_voice(planned, work)
        if a.guides:
            return 0
        do_render(env, planned, work)
        return 0
    except (GuideCastError, scenefile.SceneFileError) as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
