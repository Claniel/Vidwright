from vidwright.voice import align, polish, tokens

import numpy as np


def test_tokens_keep_punctuation_and_split_ellipsis():
    assert tokens("Wait... it knows my city!") == ["Wait…", "it", "knows", "my", "city!"]


def test_align_uses_whisper_times_for_matching_words():
    script = ["It", "knows", "my", "city."]
    heard = [("It", 0.0, 0.1), ("knows", 0.1, 0.4), ("my", 0.4, 0.5), ("city", 0.5, 0.9)]
    out = align(script, heard, 1.0)
    assert [w for w, _, _ in out] == script
    assert out[3][1:] == (0.5, 0.9)


def test_align_fills_missed_and_misheard_words():
    script = ["Open", "Unmasked", "on", "your", "phone."]
    heard = [("Open", 0.0, 0.3), ("unmask", 0.3, 0.8), ("on", 0.8, 0.9), ("phone", 1.2, 1.6)]
    out = align(script, heard, 2.0)
    starts = [s for _, s, _ in out]
    assert starts == sorted(starts)
    assert 0.3 <= out[1][1] < 0.8         # misheard word sits in its gap
    assert 0.9 <= out[3][1] < 1.2         # missing word placed between neighbours
    assert all(e > s for _, s, e in out)


def test_align_without_whisper_spreads_words_over_the_line():
    out = align(["one", "two", "three"], [], 1.5)
    assert out[0][1] == 0.0
    assert out[-1][2] <= 1.5 + 1e-6
    assert out[0][2] <= out[1][1] + 1e-6


def test_polish_trims_silence_and_sets_level():
    sr = 48000
    t = np.arange(sr) / sr
    tone = 0.5 * np.sin(2 * np.pi * 220 * t)
    x = np.concatenate([np.zeros(sr), tone, np.zeros(sr)]).astype(np.float32)
    y = polish(x, sr)
    assert len(y) < 1.3 * sr
    assert np.max(np.abs(y)) <= 0.891
    rms_db = 20 * np.log10(np.sqrt(np.mean(y ** 2)))
    assert -19.5 < rms_db < -16.5
