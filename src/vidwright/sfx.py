"""Small synthesized sound effects: mouse clicks, key presses and a quiet room tone.
Generated in code, so there are no audio files and no licensing questions."""

from __future__ import annotations

import numpy as np

from .voice import SR

_rng = np.random.default_rng(7)


def _band(n: int, lo: float, hi: float) -> np.ndarray:
    spec = np.fft.rfft(_rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1 / SR)
    spec[(freqs < lo) | (freqs > hi)] = 0
    y = np.fft.irfft(spec, n)
    return y / (np.max(np.abs(y)) + 1e-9)


def click() -> np.ndarray:
    n = int(0.03 * SR)
    t = np.arange(n) / SR
    tap = _band(n, 1500, 7000) * np.exp(-t / 0.0025) * 0.9 + _band(n, 200, 900) * np.exp(-t / 0.006) * 0.5
    out = np.zeros(int(0.1 * SR))
    out[:n] += tap
    out[int(0.065 * SR):int(0.065 * SR) + n] += tap * 0.55  # release
    return out


def key(gain: float = 1.0) -> np.ndarray:
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    return (_band(n, 900, 5000) * np.exp(-t / 0.006) * 0.8 + _band(n, 120, 500) * np.exp(-t / 0.012) * 0.6) * gain


def room(n: int, level_db: float = -58.0) -> np.ndarray:
    spec = np.fft.rfft(_rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1 / SR)
    spec = spec / np.sqrt(np.maximum(freqs, 20))
    spec[freqs > 6000] *= 0.3
    y = np.fft.irfft(spec, n)
    return y / (np.sqrt(np.mean(y ** 2)) + 1e-12) * 10 ** (level_db / 20)


def track(tl: dict, n: int) -> np.ndarray:
    """All sound effects for a recording timeline, as one mono track."""
    out = np.zeros(n, np.float32)

    def put(y, at, gain):
        s = int(at * SR)
        if 0 <= s < n:
            out[s:s + len(y)] += (y[: n - s] * gain).astype(np.float32)

    for t in tl.get("clicks", []):
        put(click(), t, 0.16)
    for t, count, ms, _field in tl.get("typing", []):
        for i in range(int(count)):
            put(key(_rng.uniform(0.6, 1.0)), t + i * ms / 1000 + _rng.uniform(-0.01, 0.01), 0.11)
    for t in tl.get("presses", []):
        put(key(1.3), t, 0.13)
    for t, combo, _ms in tl.get("keys", []):
        for i, _ in enumerate(str(combo).split("+")):
            put(key(_rng.uniform(0.8, 1.1)), t + i * 0.07, 0.12)
    return out + room(n).astype(np.float32)
