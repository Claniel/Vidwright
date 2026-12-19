"""Long video -> vertical shorts.

1. `vidwright transcribe talk.mp4` writes every word with its time.
2. You (or Claude) read it and pick the best moments into clips.json.
3. `vidwright shorts talk.mp4 clips.json` cuts each one to 9:16, keeps the speaker's
   face in frame, burns in word-by-word captions and a title, and levels the sound.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from . import compose
from .voice import cache_dir

W, H, FPS = 1080, 1920, 30


def probe(video: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration",
                          "-of", "json", str(video)], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    st = d["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return {"width": int(st["width"]), "height": int(st["height"]), "fps": float(num) / float(den or 1), "duration": float(d["format"]["duration"])}


def transcribe(video: Path, model: str = "small", language: str | None = None, log=print) -> dict:
    from faster_whisper import WhisperModel

    log(f"Transcribing {video.name} with Whisper {model} (first run downloads the model)...")
    m = WhisperModel(model, device="cpu", compute_type="int8", download_root=str(cache_dir() / "whisper"))
    segs, info = m.transcribe(str(video), language=language, word_timestamps=True, vad_filter=True, beam_size=5)
    out = {"language": info.language, "duration": info.duration, "segments": []}
    for s in segs:
        out["segments"].append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                                "words": [[w.word.strip(), round(w.start, 2), round(w.end, 2)] for w in (s.words or [])]})
    return out


YUNET_URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
YUNET_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


def _yunet_model() -> Path:
    """Small face detector (YuNet, MIT, 230 KB), downloaded once and checked."""
    import hashlib
    import urllib.request

    p = cache_dir() / "face_detection_yunet_2023mar.onnx"
    if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != YUNET_SHA:
        tmp = p.with_suffix(".part")
        urllib.request.urlretrieve(YUNET_URL, tmp)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != YUNET_SHA:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("face model download is corrupted, try again")
        tmp.replace(p)
    return p


def _faces(video: Path, start: float, end: float, info: dict, step: float = 0.2):
    """Biggest face centre (x as a 0..1 fraction) every `step` seconds, or None."""
    import cv2

    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    except AttributeError:
        pass
    sw = 480
    sh = int(info["height"] * sw / info["width"]) // 2 * 2
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{start}", "-to", f"{end}", "-i", str(video),
                          "-vf", f"fps={1 / step},scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, sh, sw, 3)
    det = cv2.FaceDetectorYN.create(str(_yunet_model()), "", (sw, sh), 0.7, 0.3, 50)
    xs = []
    for f in frames:
        _, found = det.detect(np.ascontiguousarray(f))
        if found is not None and len(found):
            x, y, w, h = max(found[:, :4].tolist(), key=lambda r: r[2] * r[3])
            xs.append((x + w / 2) / sw)
        else:
            xs.append(None)
    return xs


def _track(xs: list, n_frames: int, step: float, fps: float) -> np.ndarray:
    """Smooth camera path from sparse face positions: holds still, moves only when the face drifts."""
    known = [x for x in xs if x is not None]
    if not known:
        return np.full(n_frames, 0.5)
    filled, last = [], known[0]
    for x in xs:
        last = x if x is not None else last
        filled.append(last)
    # dead zone: only move when the face leaves the middle 12% of the crop
    cam, path = filled[0], []
    for x in filled:
        if abs(x - cam) > 0.06:
            cam += (x - cam) * 0.5
        path.append(cam)
    path = np.array(path)
    k = np.ones(5) / 5
    path = np.convolve(np.pad(path, 2, mode="edge"), k, mode="valid")
    t_src = np.arange(len(path)) * step
    t_out = np.arange(n_frames) / fps
    return np.interp(t_out, t_src, path)


def make_shorts(video: Path, clips_path: Path, out_dir: Path, words_path: Path | None = None, color: str = "#3dffa2", log=print) -> list[Path]:
    clips = json.loads(clips_path.read_text())
    if isinstance(clips, dict):
        clips = clips.get("clips", [])
    words_path = words_path or video.with_suffix(".words.json")
    if words_path.exists():
        data = json.loads(words_path.read_text())
    else:
        data = transcribe(video, log=log)
        words_path.write_text(json.dumps(data))
    words = [tuple(w) for s in data["segments"] for w in s["words"]]
    info = probe(video)
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = compose.hex_rgb(color)
    outs = []
    for n, c in enumerate(clips, 1):
        start, end = float(c["start"]), float(c["end"])
        if not 0 <= start < end <= info["duration"] + 0.5:
            raise ValueError(f"clip {n}: start/end outside the video ({info['duration']:.1f}s)")
        title = str(c.get("title", ""))
        out = out_dir / f"short-{n:02d}.mp4"
        log(f"short {n}: {start:.1f}s to {end:.1f}s  {title}")
        _render_clip(video, info, start, end, title, words, accent, out)
        outs.append(out)
    return outs


def _render_clip(video, info, start, end, title, words, accent, out):
    sw, sh = info["width"], info["height"]
    n = int((end - start) * FPS)
    vertical = sw / sh <= 0.75
    xs = [] if vertical else _faces(video, start, end, info)
    use_face = (not vertical) and sum(x is not None for x in xs) >= max(1, len(xs) * 0.4)
    path = _track(xs, n, 0.2, FPS) if use_face else np.full(n, 0.5)
    clip_words = [(w, s - start, e - start) for w, s, e in words if s >= start - 0.05 and e <= end + 0.05]
    groups = compose.caption_groups(clip_words)
    reader = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{start}", "-to", f"{end}", "-i", str(video),
                               "-vf", f"fps={FPS}", "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    writer = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                               "-ss", f"{start}", "-to", f"{end}", "-i", str(video), "-map", "0:v", "-map", "1:a?",
                               "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    assert reader.stdout and writer.stdin
    frame_bytes = sw * sh * 3
    cap_y = int(H * 0.68)
    title_img = None
    if title:
        title_img = Image.new("RGBA", (W, 330), (0, 0, 0, 0))
        compose.draw_title(title_img, title, (50, 40, W - 50, 300), accent)
    for i in range(n):
        raw = reader.stdout.read(frame_bytes)
        if len(raw) < frame_bytes:
            break
        src = Image.frombuffer("RGB", (sw, sh), raw, "raw", "RGB", 0, 1)
        if vertical:
            im = src.resize((W, H), Image.LANCZOS, box=_cover_box(src.size))
        elif use_face:
            cw = sh * W / H
            x0 = min(max(path[i] * sw - cw / 2, 0), sw - cw)
            im = src.resize((W, H), Image.LANCZOS, box=(x0, 0, x0 + cw, sh))
        else:
            im = _fit_blur(src)
        t = i / FPS
        if title_img is not None and t < 3.0:
            a = min(1.0, t / 0.2, (3.0 - t) / 0.3)
            layer = title_img.copy()
            layer.putalpha(layer.split()[3].point(lambda v: int(v * a)))
            im.paste(layer, (0, 140), layer)
        compose.draw_caption(im, groups, t, cap_y, accent, 70)
        writer.stdin.write(im.tobytes())
    writer.stdin.close()
    reader.stdout.close()
    reader.wait()
    if writer.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")


def _fit_blur(src: Image.Image) -> Image.Image:
    from PIL import ImageFilter

    bg = src.resize((W, H), Image.BILINEAR, box=_cover_box(src.size)).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", (W, H)), 0.45)
    k = W / src.width
    fg = src.resize((W, int(src.height * k)), Image.LANCZOS)
    bg.paste(fg, (0, (H - fg.height) // 2))
    return bg


def _cover_box(size):
    sw, sh = size
    cw = sh * W / H
    if cw <= sw:
        return ((sw - cw) / 2, 0, (sw + cw) / 2, sh)
    ch = sw * H / W
    return (0, (sh - ch) / 2, sw, (sh + ch) / 2)
