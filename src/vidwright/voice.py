"""Voice-over: free, local text to speech (Kokoro) plus word timings for captions.

The Kokoro model (Apache 2.0) is downloaded once (about 120 MB) into the cache folder.
Word timings come from a small Whisper model (faster-whisper) and are matched back to
the script, so captions always show your exact words.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 48000
MODEL_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br", "z": "cmn"}
WHISPER_LANG = {"en-us": "en", "en-gb": "en", "es": "es", "fr-fr": "fr", "hi": "hi", "it": "it", "ja": "ja", "pt-br": "pt", "cmn": "zh"}


def cache_dir() -> Path:
    d = Path(os.environ.get("VIDWRIGHT_CACHE") or Path.home() / ".cache" / "vidwright")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_model(log=print) -> tuple[Path, Path]:
    """Download the Kokoro model files once and check their hashes."""
    d = cache_dir() / "kokoro"
    d.mkdir(exist_ok=True)
    for name, sha in MODEL_FILES.items():
        p = d / name
        if p.exists() and _sha256(p) == sha:
            continue
        log(f"Downloading voice model {name} (one time)...")
        tmp = p.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_BASE + name, tmp)
        if _sha256(tmp) != sha:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"{name} download is corrupted (hash mismatch). Try again.")
        tmp.replace(p)
    return d / "kokoro-v1.0.int8.onnx", d / "voices-v1.0.bin"


_kokoro = None


def _engine():
    global _kokoro
    if _kokoro is None:
        try:
            from kokoro_onnx import Kokoro
        except ImportError as e:
            raise RuntimeError("Voice needs kokoro-onnx: pip install kokoro-onnx") from e
        model, voices = ensure_model()
        _kokoro = Kokoro(str(model), str(voices))
    return _kokoro


def list_voices() -> list[str]:
    return sorted(_engine().get_voices())


def lang_of(voice: str) -> str:
    return LANGS.get(voice[:1], "en-us")


def _resample(x: np.ndarray, sr_in: int, sr_out: int = SR) -> np.ndarray:
    if sr_in == sr_out:
        return x.astype(np.float32)
    n = int(round(len(x) * sr_out / sr_in))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def polish(x: np.ndarray, sr: int = SR, target_db: float = -18.0) -> np.ndarray:
    """Trim silence at both ends, set a steady level and add tiny fades."""
    x = np.asarray(x, np.float32)
    win = max(1, int(0.01 * sr))
    env = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, mode="same"))
    loud = np.where(env > 10 ** (-45 / 20))[0]
    if len(loud):
        a = max(0, loud[0] - int(0.03 * sr))
        b = min(len(x), loud[-1] + int(0.08 * sr))
        x = x[a:b]
    rms = float(np.sqrt(np.mean(x ** 2))) or 1.0
    x = x * (10 ** (target_db / 20) / rms)
    peak = float(np.max(np.abs(x))) if len(x) else 0
    if peak > 0.89:
        x = x * (0.89 / peak)
    f = min(len(x) // 2, int(0.012 * sr))
    if f:
        x[:f] *= np.linspace(0, 1, f)
        x[-f:] *= np.linspace(1, 0, f)
    return x


def speak(text: str, voice: str = "am_michael", speed: float = 1.0) -> np.ndarray:
    """Text to a mono float32 array at 48 kHz."""
    if voice[:1] in ("j", "z"):
        raise RuntimeError(f"{voice}: Japanese and Chinese voices are not supported yet. Use an English, Spanish, French, Italian, Portuguese or Hindi voice.")
    samples, sr = _engine().create(text, voice=voice, speed=float(speed), lang=lang_of(voice))
    return polish(_resample(np.asarray(samples), sr))


# ---------- word timings ----------

def tokens(text: str) -> list[str]:
    """Words as shown in captions (keeps punctuation attached)."""
    return [t for t in re.split(r"\s+", text.replace("...", "… ").strip()) if t and t != "…"]


def _norm(w: str) -> str:
    return re.sub(r"[^\w]+", "", w.lower())


def align(script: list[str], heard: list[tuple[str, float, float]], duration: float) -> list[tuple[str, float, float]]:
    """Give every script word a start and end time, using the words Whisper heard.

    Matching words take Whisper's times. Words Whisper missed or misspelled get times
    spread evenly between their neighbours, so captions never jump around.
    """
    out: list[list] = [[w, None, None] for w in script]
    sm = difflib.SequenceMatcher(a=[_norm(w) for w in script], b=[_norm(h[0]) for h in heard], autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            out[a + k][1], out[a + k][2] = heard[b + k][1], heard[b + k][2]
    # fill gaps by spreading time over character counts
    i = 0
    while i < len(out):
        if out[i][1] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j][1] is None:
            j += 1
        t0 = out[i - 1][2] if i > 0 else 0.0
        t1 = out[j][1] if j < len(out) else duration
        if t1 <= t0:
            t1 = t0 + 0.12 * (j - i)
        weights = [max(1, len(_norm(w[0]))) for w in out[i:j]]
        total = sum(weights)
        t = t0
        for k, wgt in zip(range(i, j), weights):
            d = (t1 - t0) * wgt / total
            out[k][1], out[k][2] = t, t + d
            t += d
        i = j
    # keep order and minimal length
    last = 0.0
    for w in out:
        w[1] = max(w[1], last)
        w[2] = max(w[2], w[1] + 0.08)
        last = w[1]
    return [(w, round(s, 3), round(e, 3)) for w, s, e in out]


_whisper = {}


def heard_words(audio: np.ndarray, lang: str = "en") -> list[tuple[str, float, float]]:
    """Word timestamps from faster-whisper. Returns [] if it is not installed."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return []
    name = "base.en" if lang == "en" else "base"
    if name not in _whisper:
        _whisper[name] = WhisperModel(name, device="cpu", compute_type="int8", download_root=str(cache_dir() / "whisper"))
    x16 = _resample(audio, SR, 16000)
    segs, _ = _whisper[name].transcribe(x16, language=lang, word_timestamps=True, beam_size=1, vad_filter=False)
    return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or [])]


@dataclass
class Line:
    text: str
    wav: Path
    duration: float
    words: list[tuple[str, float, float]]


def make_lines(texts: list[str], voice: dict, out_dir: Path, log=print) -> list[Line | None]:
    """Speak every non-empty line once and cache the result next to the video."""
    import soundfile as sf

    out_dir.mkdir(parents=True, exist_ok=True)
    name, speed = voice.get("name", "am_michael"), float(voice.get("speed", 1.0))
    lang = WHISPER_LANG.get(lang_of(name), "en")
    lines: list[Line | None] = []
    for i, text in enumerate(texts):
        if not text:
            lines.append(None)
            continue
        key = hashlib.sha1(f"{name}|{speed}|{text}".encode()).hexdigest()[:12]
        wav, meta = out_dir / f"line{i:02d}-{key}.wav", out_dir / f"line{i:02d}-{key}.json"
        if wav.exists() and meta.exists():
            m = json.loads(meta.read_text())
            lines.append(Line(text, wav, m["duration"], [tuple(w) for w in m["words"]]))
            continue
        log(f"  voice {i + 1}/{len(texts)}: {text}")
        audio = speak(text, name, speed)
        duration = len(audio) / SR
        words = align(tokens(text), heard_words(audio, lang), duration)
        sf.write(wav, audio, SR, subtype="PCM_16")
        meta.write_text(json.dumps({"text": text, "duration": duration, "words": words}))
        lines.append(Line(text, wav, duration, words))
    return lines


def read_wav(path: Path) -> np.ndarray:
    import soundfile as sf

    x, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return _resample(x, sr)


def ffmpeg_ok() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False
