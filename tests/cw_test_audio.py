"""Synthetic CW audio generators for the host-side decoder tests (16 kHz int16).

Helpers shared by the CW decoder test-suite, kept here so it needs nothing outside this tree."""

import math
import random
from array import array

RATE = 16000
ALPHABET = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                    ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- "
                    ".--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. "
                    "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.".split(), strict=True))


class Colored:
    """Band-limited noise: adjacent samples correlate like real AF output."""

    def __init__(self, rng, amp):
        self.rng, self.amp = rng, amp
        self.window = [0.0, 0.0, 0.0, 0.0]

    def next(self):
        self.window = self.window[1:] + [self.rng.uniform(-self.amp, self.amp)]
        return sum(self.window) / 2


def audio(segments, pitch, *, noise=0, jitter=0, pause_units=7, soft=0):
    """soft: fixed rise/fall time in milliseconds, like real keying shaping."""
    rng = random.Random(2120)
    gen = Colored(rng, noise) if noise else None
    output = array("h")

    def interval(mark, units, dot):
        count = round(units * dot * (1 + rng.uniform(-jitter, jitter)))
        start = len(output)
        ramp = round(soft * RATE / 1000)
        for i in range(count):
            level = 1.0
            if ramp:
                level = min(1.0, min(i, count - 1 - i) / ramp)
            value = (gen.next() if gen else 0)
            if mark:
                value += 4000 * level * math.sin(2 * math.pi * pitch * (start + i) / RATE)
            output.append(int(round(value)))

    interval(False, 2, RATE // 10)
    for text, wpm in segments:
        dot = RATE * 1.2 / wpm
        words = text.split()
        for word_index, word in enumerate(words):
            for letter_index, letter in enumerate(word):
                for mark_index, mark in enumerate(ALPHABET[letter]):
                    if mark_index:
                        interval(False, 1, dot)
                    interval(True, 1 if mark == "." else 3, dot)
                if letter_index + 1 < len(word):
                    interval(False, 3, dot)
            if word_index + 1 < len(words):
                interval(False, 7, dot)
        interval(False, pause_units, dot)
    return output


def raw_audio(letters, pitch, wpm=20, *, noise=0):
    """Morse from explicit element patterns, one letter per list entry."""
    rng = random.Random(9)
    gen = Colored(rng, noise) if noise else None
    output = array("h")
    dot = RATE * 1.2 / wpm

    def interval(mark, units):
        start = len(output)
        output.extend(round((gen.next() if gen else 0) +
                            (4000 * math.sin(2 * math.pi * pitch * (start + i) / RATE) if mark else 0))
                      for i in range(round(units * dot)))

    interval(False, 2)
    for index, pattern in enumerate(letters):
        for mark_index, mark in enumerate(pattern):
            if mark_index:
                interval(False, 1)
            interval(True, 1 if mark == "." else 3)
        interval(False, 3 if index + 1 < len(letters) else 7)
    interval(False, 20)
    return output


def dash_fade_audio():
    """Six Ks at 20 WPM, with a 28 ms dropout in the final K's first dash."""
    samples = raw_audio(["-.-"] * 6, 600)
    dot = RATE * 60 // 1000
    dash_center = (2 + 5 * 12) * dot + 3 * dot // 2
    half_fade = 14 * RATE // 1000
    samples[dash_center - half_fade:dash_center + half_fade] = array("h", [0]) * (2 * half_fade)
    return samples
