"""
Make the notification sounds in static/sounds/ (run once: python make_sounds.py).

Each is synthesized from sine waves with Python's standard library, so the
sounds are original (no samples from other apps):
  - like.wav:   a secret admirer. Two quick, soft "bloops" that bend upward.
  - match.wav:  you liked each other. A bright four-note arpeggio up to a ringing chord.
  - weekly.wav: your Weekly Match. A rising shimmer, then sparkly bell tones.

AI citation: this file was generated with the help of Claude (Anthropic).
"""

import math
import random
import struct
import wave

RATE = 22050


def silence(seconds):
    return [0.0] * int(RATE * seconds)


def tone(start_hz, seconds, end_hz=None, volume=0.5, attack=0.005, decay=6.0, harmonics=((1, 1.0),)):
    """A note that can bend from start_hz to end_hz, with a quick attack and an exponential fade."""
    end_hz = end_hz or start_hz
    samples, phase = [], 0.0
    count = int(RATE * seconds)
    for i in range(count):
        t = i / RATE
        hz = start_hz + (end_hz - start_hz) * (i / count)
        phase += 2 * math.pi * hz / RATE
        envelope = min(1.0, t / attack) * math.exp(-decay * t)
        samples.append(volume * envelope * sum(level * math.sin(phase * n) for n, level in harmonics))
    return samples


def mix(*parts):
    """Overlay (offset_seconds, samples) pairs."""
    length = max(int(offset * RATE) + len(s) for offset, s in parts)
    out = [0.0] * length
    for offset, s in parts:
        start = int(offset * RATE)
        for i, value in enumerate(s):
            out[start + i] += value
    return out


def save(name, samples):
    peak = max(abs(s) for s in samples) or 1
    with wave.open(f"static/sounds/{name}.wav", "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(b"".join(struct.pack("<h", int(32000 * 0.85 * s / peak)) for s in samples))


BRIGHT = ((1, 1.0), (2, 0.25), (3, 0.08))
BELL = ((1, 1.0), (2.76, 0.3), (5.4, 0.12))

like = mix((0, tone(740, 0.16, 1180, decay=18, harmonics=BRIGHT)),
           (0.14, tone(990, 0.22, 1480, decay=14, harmonics=BRIGHT)))
save("like", like)

match = mix(*[(i * 0.09, tone(hz, 0.5, decay=7, harmonics=BRIGHT, volume=0.45)) for i, hz in enumerate([1047, 1319, 1568])],
            (0.27, tone(2093, 0.9, decay=4, harmonics=BRIGHT, volume=0.5)),
            (0.27, tone(1568, 0.9, decay=4, harmonics=BRIGHT, volume=0.3)),
            (0.27, tone(1319, 0.9, decay=4, harmonics=BRIGHT, volume=0.25)))
save("match", match)

random.seed(8)
sparkles = [(0.38 + 0.11 * i, tone(hz, 0.9, decay=5, harmonics=BELL, volume=0.32))
            for i, hz in enumerate(random.sample([1568, 1760, 2093, 2349, 2637, 3136, 3520], 6))]
weekly = mix((0, tone(520, 0.45, 1560, attack=0.15, decay=2.5, volume=0.35, harmonics=((1, 1.0), (2, 0.3)))),
             (0.36, tone(1047, 1.3, decay=2.2, harmonics=BELL, volume=0.4)),
             *sparkles)
save("weekly", weekly)
print("made static/sounds/like.wav, match.wav, weekly.wav")
