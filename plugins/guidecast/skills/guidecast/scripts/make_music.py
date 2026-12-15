"""Compose an original calm ambient music bed with the standard library only.

    make_music.py <out.wav> --seconds N [--seed 7] [--key D]

Why: no licensed music exists on the machine and downloads are not wanted, so
the bed is synthesised locally. D major, Imaj7 - vi7 - IVmaj7 - Vsus4 at about
64 BPM, soft additive-synth pads (a few partials, slow attack and release), a
quiet bass an octave down, a sparse pentatonic melody, gentle stereo width.
Generation takes roughly real time (pure Python, 32 kHz).
"""
from __future__ import annotations

import argparse
import array
import math
import random
import sys
import wave

SR = 32000
BPM = 64.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT                       # one chord per bar

# semitone offsets from the key root (0 = root)
PROGRESSION = [
    [0, 4, 7, 11],                   # Imaj7
    [9, 12, 16, 19],                 # vi7   (B D F# A, voiced above)
    [5, 9, 12, 16],                  # IVmaj7
    [7, 12, 14, 19],                 # Vsus4 (A D E A)
]
BASS = [0, 9, 5, 7]                  # roots of the chords, two octaves down
PENTA = [0, 2, 4, 7, 9, 12, 14, 16]  # major pentatonic for the melody
KEYS = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6,
        "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}
ROOT_D4 = 293.665  # D4 in Hz


def note_hz(semis_from_root: int, key_offset: int) -> float:
    return ROOT_D4 * 2 ** ((semis_from_root + key_offset - 2) / 12.0)


def render_note(freq: float, seconds: float, attack: float, release: float,
                partials, detune: float, phase: float):
    """Return a list of floats: an additive pad tone with an AR envelope."""
    n = int(seconds * SR)
    a = max(1, int(attack * SR))
    r = max(1, int(release * SR))
    sus_end = max(a, n - r)
    out = [0.0] * n
    for k, amp in enumerate(partials, start=1):
        w = 2 * math.pi * freq * k * (1 + detune * (k - 1)) / SR
        ph = phase * k
        s = math.sin
        part = [amp * s(w * i + ph) for i in range(n)]
        for i in range(n):
            out[i] += part[i]
    # envelope
    for i in range(min(a, n)):
        out[i] *= (i / a) ** 2
    for i in range(sus_end, n):
        out[i] *= max(0.0, (n - i) / r) ** 1.5
    return out


def compose(seconds: float, seed: int, key: str, progress=None):
    rng = random.Random(seed)
    key_offset = KEYS[key.upper()]
    total_n = int(seconds * SR) + SR * 4  # tail for releases
    left = [0.0] * total_n
    right = [0.0] * total_n

    def add(samples, start_s: float, gain: float, pan: float):
        start = int(start_s * SR)
        gl, gr = gain * math.cos((pan + 1) * math.pi / 4), gain * math.sin((pan + 1) * math.pi / 4)
        end = min(total_n, start + len(samples))
        for i in range(start, end):
            v = samples[i - start]
            left[i] += v * gl
            right[i] += v * gr

    pad_partials = [1.0, 0.35, 0.12, 0.05]
    bass_partials = [1.0, 0.2]
    bars = int(math.ceil(seconds / BAR)) + 1
    for bar in range(bars):
        chord = PROGRESSION[bar % 4]
        t0 = bar * BAR
        if progress:
            progress(bar, bars)
        # pads: each chord tone slightly staggered, slow swell, long release
        for j, semis in enumerate(chord):
            f = note_hz(semis, key_offset)
            dur = BAR * 1.35
            tone = render_note(f, dur, attack=1.4 + rng.random() * 0.6, release=1.8,
                               partials=pad_partials, detune=0.0006, phase=rng.random() * 6.28)
            pan = -0.5 + j * (1.0 / max(1, len(chord) - 1)) + rng.uniform(-0.1, 0.1)
            add(tone, t0 + j * 0.18, gain=0.11, pan=max(-0.8, min(0.8, pan)))
        # bass: root two octaves down, very soft
        fb = note_hz(BASS[bar % 4], key_offset) / 4
        bass = render_note(fb, BAR * 1.1, attack=0.9, release=1.2, partials=bass_partials,
                           detune=0.0, phase=0.0)
        add(bass, t0, gain=0.14, pan=0.0)
        # melody: one or two sparse notes every other bar
        if bar % 2 == 1 and rng.random() < 0.85:
            for _ in range(rng.choice([1, 1, 2])):
                semis = rng.choice(PENTA) + 12
                fm = note_hz(semis, key_offset)
                onset = t0 + rng.choice([0.0, BEAT, 2 * BEAT, 2.5 * BEAT])
                mel = render_note(fm, BEAT * 2.5, attack=0.5, release=1.6,
                                  partials=[1.0, 0.15], detune=0.0, phase=rng.random() * 6.28)
                add(mel, onset, gain=0.05, pan=rng.uniform(-0.4, 0.4))

    # trim to requested length with a fade-out, normalise to -9 dBFS peak
    n = int(seconds * SR)
    fade = int(min(3.0, seconds / 4) * SR)
    for i in range(n - fade, n):
        g = (n - i) / fade
        left[i] *= g
        right[i] *= g
    left, right = left[:n], right[:n]
    peak = max(1e-9, max(max(abs(v) for v in left), max(abs(v) for v in right)))
    gain = 10 ** (-9 / 20) / peak
    pcm = array.array("h")
    for l_, r_ in zip(left, right):
        pcm.append(int(max(-32767, min(32767, l_ * gain * 32767))))
        pcm.append(int(max(-32767, min(32767, r_ * gain * 32767))))
    return pcm


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="output .wav")
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--key", default="D", choices=sorted(KEYS, key=lambda k: (len(k), k)))
    a = ap.parse_args(argv)
    if a.seconds <= 0 or a.seconds > 3600:
        print("--seconds must be between 0 and 3600", file=sys.stderr)
        return 2

    def progress(bar, bars):
        print(f"\r  composing bar {bar + 1}/{bars}", end="", flush=True)

    pcm = compose(a.seconds, a.seed, a.key, progress)
    print()
    with wave.open(a.out, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"wrote {a.out}: {a.seconds:.1f} s, key {a.key} major, seed {a.seed}, {SR} Hz stereo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
