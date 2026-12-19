"""Turns a recording timeline into the final video: browser frame, cursor, camera moves,
captions, title, sound effects, voice and music."""

from __future__ import annotations

import base64
import io
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import sfx
from .voice import SR, read_wav

ASSETS = Path(__file__).parent / "assets"
FPS = 30


def font(size: int, weight: str = "Black", family: str = "Montserrat") -> ImageFont.FreeTypeFont:
    return _font(family, int(size), weight)


@lru_cache(maxsize=64)
def _font(family: str, size: int, weight: str):
    f = ImageFont.truetype(str(ASSETS / "fonts" / f"{family}.ttf"), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def last_before(rows, t, key=lambda r: r[0]):
    """Last row whose time is <= t (rows sorted by time)."""
    lo, hi, best = 0, len(rows) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        if key(rows[mid]) <= t:
            best, lo = rows[mid], mid + 1
        else:
            hi = mid - 1
    return best


# ---------------------------------------------------------------- browser frame

class Chrome:
    """Draws a Chrome-like window frame (tab strip + toolbar) at a given scale."""

    def __init__(self, width_css: int, scale: float):
        self.w, self.s = width_css, scale
        self.h = 84

    def px(self, v: float) -> int:
        return int(round(v * self.s))

    def draw(self, tab_title: str, icon_b64: str, incognito: bool, address: str, mode: str, caret: bool) -> Image.Image:
        W = self.px(self.w)
        bg = (28, 28, 28) if incognito else (32, 33, 36)
        bar = (60, 60, 60) if incognito else (53, 54, 58)
        im = Image.new("RGB", (W, self.px(self.h)), bg)
        d = ImageDraw.Draw(im)
        # tab
        tx, tw = self.px(8), self.px(min(240, self.w * 0.42))
        d.rounded_rectangle([tx, self.px(8), tx + tw, self.px(44)], radius=self.px(8), fill=bar)
        ix = tx + self.px(12)
        icon = _icon(icon_b64, self.px(16))
        if icon is not None:
            im.paste(icon, (ix, self.px(18)), icon)
        elif tab_title and tab_title not in ("New Tab", "New Incognito Tab"):
            d.ellipse([ix, self.px(18), ix + self.px(16), self.px(34)], fill=(138, 180, 248))
        title_font = font(self.px(12.5), "Regular", "Inter")
        title = _ellipsize(d, tab_title or "New Tab", title_font, tw - self.px(58))
        d.text((ix + self.px(24), self.px(26)), title, font=title_font, fill=(232, 234, 237), anchor="lm")
        d.text((tx + tw - self.px(16), self.px(26)), "×", font=font(self.px(15), "Regular", "Inter"), fill=(180, 180, 180), anchor="mm")
        d.text((tx + tw + self.px(18), self.px(25)), "+", font=font(self.px(20), "Regular", "Inter"), fill=(200, 200, 200), anchor="mm")
        # window buttons
        for k, ch in enumerate(("–", "□", "×")):
            d.text((W - self.px(23 + 46 * (2 - k)), self.px(16)), ch, font=font(self.px(14), "Regular", "Inter"), fill=(210, 210, 210), anchor="mm")
        # toolbar
        d.rectangle([0, self.px(44), W, self.px(self.h)], fill=bar)
        for k, ch in enumerate(("←", "→", "↻")):
            d.text((self.px(22 + 32 * k), self.px(64)), ch, font=font(self.px(16), "Regular", "Inter"), fill=(196, 199, 197), anchor="mm")
        ox0, ox1 = self.px(112), W - self.px(150 if incognito else 60)
        omni = (40, 40, 40) if incognito else (32, 33, 36)
        d.rounded_rectangle([ox0, self.px(48), ox1, self.px(80)], radius=self.px(16), fill=omni,
                            outline=(138, 180, 248) if mode in ("focus", "typing") else None, width=max(1, self.px(2)))
        f = font(self.px(14), "Regular", "Inter")
        x = ox0 + self.px(16)
        if mode == "url" and address:
            _lock(d, x, self.px(64), self.s)
            x += self.px(20)
            host, _, rest = address.partition("/")
            d.text((x, self.px(64)), host, font=f, fill=(232, 234, 237), anchor="lm")
            if rest:
                hx = x + d.textlength(host, font=f)
                d.text((hx, self.px(64)), "/" + rest, font=f, fill=(154, 160, 166), anchor="lm")
        else:
            if address:
                d.text((x, self.px(64)), address, font=f, fill=(232, 234, 237), anchor="lm")
                x += d.textlength(address, font=f)
            elif mode == "empty":
                d.text((x, self.px(64)), "Search Google or type a URL", font=f, fill=(154, 160, 166), anchor="lm")
            if mode in ("focus", "typing") and caret:
                d.line([x + 1, self.px(56), x + 1, self.px(72)], fill=(232, 234, 237), width=max(1, self.px(1.2)))
        if incognito:
            d.rounded_rectangle([W - self.px(140), self.px(50), W - self.px(46), self.px(78)], radius=self.px(14), fill=(95, 99, 104))
            d.text((W - self.px(93), self.px(64)), "Incognito", font=font(self.px(12.5), "Medium", "Inter"), fill=(232, 234, 237), anchor="mm")
        d.text((W - self.px(24), self.px(64)), "⋮", font=font(self.px(16), "Bold", "Inter"), fill=(196, 199, 197), anchor="mm")
        return im


def _lock(d: ImageDraw.ImageDraw, x: float, cy: float, s: float):
    w, h = 9 * s, 7 * s
    d.rounded_rectangle([x, cy - h / 2 + 2 * s, x + w, cy + h / 2 + 2 * s], radius=1.5 * s, fill=(196, 199, 197))
    d.arc([x + 1.5 * s, cy - 6.5 * s, x + w - 1.5 * s, cy + 1 * s], 180, 360, fill=(196, 199, 197), width=max(1, int(1.6 * s)))


def _ellipsize(d, text, f, max_w):
    if d.textlength(text, font=f) <= max_w:
        return text
    while text and d.textlength(text + "…", font=f) > max_w:
        text = text[:-1]
    return text + "…"


@lru_cache(maxsize=16)
def _icon(b64: str, size: int):
    if not b64:
        return None
    try:
        im = Image.open(io.BytesIO(base64.b64decode(b64)))
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        return im.convert("RGBA").resize((size, size), Image.LANCZOS)
    except Exception:
        return None


@lru_cache(maxsize=4)
def cursor_image(scale: float) -> Image.Image:
    s = 4
    pts = [(3, 2), (3, 20), (8, 15), (11.5, 22.5), (14.5, 21), (11, 13.8), (18, 13.8)]
    big = Image.new("RGBA", (26 * s, 26 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.polygon([(x * s, y * s) for x, y in pts], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
    d.line([(x * s, y * s) for x, y in pts + pts[:1]], fill=(0, 0, 0, 255), width=int(1.5 * s), joint="curve")
    size = int(26 * scale)
    shadow = big.split()[3].filter(ImageFilter.GaussianBlur(3 * s)).point(lambda v: v * 0.35)
    out = Image.new("RGBA", big.size, (0, 0, 0, 0))
    out.paste((0, 0, 0, 255), (s, 2 * s), shadow)
    out.alpha_composite(big)
    return out.resize((size, size), Image.LANCZOS)


# ---------------------------------------------------------------- window renderer

class Window:
    """Renders the recorded browser window (frame + page + cursor + hints) at time t."""

    def __init__(self, rec_dir: Path, tl: dict):
        self.dir, self.tl = rec_dir, tl
        self.vw, self.vh = tl["viewport"]
        self.s = tl["scale"]
        self.top = tl["top"]
        self.chrome = Chrome(self.vw, self.s) if tl["frame"] else None
        self.W, self.H = int(self.vw * self.s), int((self.vh + self.top) * self.s)
        self._cache: dict[str, Image.Image] = {}
        self.by_pid: dict[int, list] = {}
        for row in tl["frames"]:
            self.by_pid.setdefault(row[2] if len(row) > 2 else 1, []).append(row)
        self._chrome_cache: dict[tuple, Image.Image] = {}

    def page(self, t: float) -> Image.Image:
        pages = self.tl.get("pages") or [[0.0, 1]]
        pid = (last_before(pages, t) or pages[0])[1]
        rows = self.by_pid.get(pid, [])
        f = last_before(rows, t) if rows else None
        addr = last_before(self.tl["address"], t)
        if f is None or (self.chrome and addr and addr[2] in ("empty", "focus", "typing")):
            tab = last_before(self.tl["tabs"], t) or [0, "", "", False]
            return self.blank(bool(tab[3]))
        name = f[1]
        if name not in self._cache:
            if len(self._cache) > 6:
                self._cache.clear()
            im = Image.open(self.dir / name).convert("RGB")
            if im.size != (self.W, int(self.vh * self.s)):
                im = im.resize((self.W, int(self.vh * self.s)), Image.LANCZOS)
            self._cache[name] = im
        return self._cache[name]

    @lru_cache(maxsize=2)
    def blank(self, incognito: bool) -> Image.Image:
        """New tab page shown before the first frame of a new window arrives."""
        size = (self.W, int(self.vh * self.s))
        im = Image.new("RGB", size, (53, 54, 58) if incognito else (32, 33, 36))
        if incognito:
            d = ImageDraw.Draw(im)
            d.text((size[0] / 2, size[1] * 0.32), "You've gone Incognito", font=font(int(26 * self.s), "Regular", "Inter"), fill=(232, 234, 237), anchor="mm")
            d.text((size[0] / 2, size[1] * 0.32 + 40 * self.s), "Others who use this device won't see your activity.",
                   font=font(int(14 * self.s), "Regular", "Inter"), fill=(189, 193, 198), anchor="mm")
        return im

    def cursor(self, t: float):
        rows = self.tl["cursor"]
        r = last_before(rows, t)
        if r is None:
            return rows[0][1], rows[0][2]
        i = rows.index(r)
        if i + 1 < len(rows) and rows[i + 1][0] - r[0] < 0.1:
            n = rows[i + 1]
            k = (t - r[0]) / max(1e-6, n[0] - r[0])
            return r[1] + (n[1] - r[1]) * k, r[2] + (n[2] - r[2]) * k
        return r[1], r[2]

    def render(self, t: float) -> Image.Image:
        im = Image.new("RGB", (self.W, self.H))
        im.paste(self.page(t), (0, int(self.top * self.s)))
        if self.chrome:
            tab = last_before(self.tl["tabs"], t) or [0, "New Tab", "", False]
            addr = last_before(self.tl["address"], t) or [0, "", "empty"]
            caret = addr[2] in ("focus", "typing") and (addr[2] == "typing" or int(t * 2) % 2 == 0)
            key = (tab[1], tab[2][:32], tab[3], addr[1], addr[2], caret)
            if key not in self._chrome_cache:
                if len(self._chrome_cache) > 64:
                    self._chrome_cache.clear()
                self._chrome_cache[key] = self.chrome.draw(tab[1], tab[2], tab[3], addr[1], addr[2], caret)
            im.paste(self._chrome_cache[key], (0, 0))
        d = ImageDraw.Draw(im, "RGBA")
        cx, cy = self.cursor(t)
        for c in self.tl["clicks"]:
            if 0 <= t - c < 0.45:
                p = (t - c) / 0.45
                r = (8 + 22 * p) * self.s
                d.ellipse([cx * self.s - r, cy * self.s - r, cx * self.s + r, cy * self.s + r],
                          outline=(61, 255, 162, int(255 * (1 - p))), width=max(2, int(3 * self.s)))
        cur = cursor_image(self.s)
        im.paste(cur, (int(cx * self.s - 3 * self.s), int(cy * self.s - 2 * self.s)), cur)
        for k in self.tl["keys"]:
            if 0 <= t - k[0] < k[2] / 1000:
                self._keys(im, k[1], (t - k[0]) / (k[2] / 1000))
        return im

    def _keys(self, im: Image.Image, combo: str, p: float):
        d = ImageDraw.Draw(im, "RGBA")
        f = font(int(34 * self.s), "Bold", "Inter")
        keys = [k.strip() for k in combo.split("+")]
        widths = [d.textlength(k, font=f) + 44 * self.s for k in keys]
        plus = 34 * self.s
        total = sum(widths) + plus * (len(keys) - 1)
        x = (self.W - total) / 2
        y = self.H * 0.45
        alpha = int(255 * min(1, (1 - p) * 4, p * 8))
        for k, w in zip(keys, widths):
            d.rounded_rectangle([x, y, x + w, y + 74 * self.s], radius=12 * self.s, fill=(60, 64, 67, alpha), outline=(154, 160, 166, alpha), width=int(2 * self.s))
            d.rectangle([x + 4 * self.s, y + 66 * self.s, x + w - 4 * self.s, y + 72 * self.s], fill=(40, 42, 45, alpha))
            d.text((x + w / 2, y + 33 * self.s), k, font=f, fill=(255, 255, 255, alpha), anchor="mm")
            x += w
            if k != keys[-1]:
                d.text((x + plus / 2, y + 33 * self.s), "+", font=f, fill=(255, 255, 255, alpha), anchor="mm")
                x += plus


# ---------------------------------------------------------------- camera

def camera(tl: dict, t: float, region: tuple[int, int], win_size: tuple[int, int]):
    """Crop box (in window pixels) that follows the focus points smoothly."""
    s = tl["scale"]
    rows = tl["focus"]
    cur = last_before(rows, t) or rows[0]
    i = rows.index(cur)
    prev = rows[i - 1] if i > 0 else cur
    k = ease((t - cur[0]) / 0.65)
    cx, cy, size = [prev[j] + (cur[j] - prev[j]) * k for j in (1, 2, 3)]
    W, H = win_size
    rw, rh = region
    aspect = rw / rh
    cw = min(size * s * 1.08, W, H * aspect)
    ch = cw / aspect
    if ch > H:
        ch, cw = H, H * aspect
    x0 = min(max(cx * s - cw / 2, 0), W - cw)
    y0 = min(max(cy * s - ch * 0.45, 0), H - ch)
    return x0, y0, x0 + cw, y0 + ch


# ---------------------------------------------------------------- captions and title

def caption_groups(words: list[tuple[str, float, float]], max_words: int = 3, max_chars: int = 18):
    groups, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x[0] for x in cur)
        if len(cur) >= max_words or w[0][-1:] in ".,!?;:…" or len(text) > max_chars:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def draw_caption(base: Image.Image, groups, t: float, center_y: int, color, size: int):
    g = None
    for i, grp in enumerate(groups):
        nxt = groups[i + 1][0][1] if i + 1 < len(groups) else grp[-1][2] + 0.5
        if grp[0][1] - 0.05 <= t < min(nxt - 0.05, grp[-1][2] + 0.5):
            g = grp
            break
    if not g:
        return
    f = font(size)
    words = [w[0].upper() for w in g]
    tmp = ImageDraw.Draw(base)
    gap = size * 0.33
    widths = [tmp.textlength(w, font=f) for w in words]
    total = sum(widths) + gap * (len(words) - 1)
    max_w = base.width * 0.9
    scale = min(1.0, max_w / max(total, 1))
    pop = 1 + 0.1 * max(0.0, 1 - (t - g[0][1]) / 0.12)
    layer = Image.new("RGBA", (int(total + size * 1.2), int(size * 2.1)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    x = size * 0.6
    for (txt, s0, e0), w, up in zip(g, widths, words):
        active = s0 - 0.03 <= t < max(e0, s0 + 0.18)
        ld.text((x, size * 0.45), up, font=f, fill=color if active else (255, 255, 255), stroke_width=max(3, size // 8), stroke_fill=(0, 0, 0))
        x += w + gap
    k = scale * pop
    if abs(k - 1) > 0.001:
        layer = layer.resize((max(1, int(layer.width * k)), max(1, int(layer.height * k))), Image.BICUBIC)
    shadow = layer.split()[3].filter(ImageFilter.GaussianBlur(size / 7)).point(lambda v: v * 0.5)
    px, py = (base.width - layer.width) // 2, int(center_y - layer.height / 2)
    base.paste((0, 0, 0), (px, py + size // 12), shadow)
    base.paste(layer, (px, py), layer)


def _wrap_balanced(d, words, f, max_w, max_lines=3):
    """Fewest lines that fit, then the break that makes lines most even."""
    widths = [d.textlength(w, font=f) for w, _ in words]
    space = d.textlength(" ", font=f)

    def line_w(i, j):
        return sum(widths[i:j]) + space * (j - i - 1)

    n = len(words)
    for k in range(1, max_lines + 1):
        best, best_score = None, None
        if k == 1:
            cuts_list = [()]
        elif k == 2:
            cuts_list = [(a,) for a in range(1, n)]
        else:
            cuts_list = [(a, b) for a in range(1, n - 1) for b in range(a + 1, n)]
        for cuts in cuts_list:
            bounds = [0, *cuts, n]
            ws = [line_w(bounds[i], bounds[i + 1]) for i in range(k)]
            if max(ws) > max_w:
                continue
            score = max(ws) - min(ws) + (200 if k > 1 and bounds[-2] == n - 1 else 0)  # avoid a lonely last word
            if best_score is None or score < best_score:
                best, best_score = bounds, score
        if best:
            return [words[best[i]:best[i + 1]] for i in range(k)]
    return None


def draw_title(base: Image.Image, title: str, box: tuple[int, int, int, int], color):
    """Big title on even lines. Words in *stars* get the accent color."""
    x0, y0, x1, y1 = box
    words = []
    for p in re.split(r"(\*[^*]+\*)", title):
        acc = p.startswith("*") and p.endswith("*")
        words += [(w, acc) for w in p.strip("*").split()]
    if not words:
        return
    d = ImageDraw.Draw(base)
    lines, size, f = [words], 30, font(30)
    for size in range(92, 30, -4):
        f = font(size)
        wrapped = _wrap_balanced(d, words, f, (x1 - x0) * 0.94)
        if wrapped and len(wrapped) * size * 1.15 <= (y1 - y0) * 0.92:
            lines = wrapped
            break
    lh = size * 1.15
    y = y0 + ((y1 - y0) - lh * len(lines)) / 2 + lh / 2
    space = d.textlength(" ", font=f)
    for line in lines:
        widths = [d.textlength(w, font=f) for w, _ in line]
        x = x0 + ((x1 - x0) - (sum(widths) + space * (len(line) - 1))) / 2
        for (w, acc), wd in zip(line, widths):
            d.text((x, y), w, font=f, fill=color if acc else (255, 255, 255), anchor="lm", stroke_width=2, stroke_fill=(0, 0, 0))
            x += wd + space
        y += lh


# ---------------------------------------------------------------- layout

def layout(fmt: str, has_title: bool):
    """(canvas size, screen region box, caption y, title box) for each format."""
    if fmt == "vertical":
        W, H = 1080, 1920
        top = 380 if has_title else 200
        return (W, H), (0, top, W, H), top + 40, (40, 60, W - 40, top - 20) if has_title else None
    if fmt == "square":
        W, H = 1080, 1080
        top = 170 if has_title else 0
        return (W, H), (0, top, W, H), H - 170, (30, 20, W - 30, top - 10) if has_title else None
    W, H = 1920, 1080
    return (W, H), (0, 0, W, H), H - 150, None


def background(size, accent):
    W, H = size
    y = np.linspace(0, 1, H)[:, None]
    base = np.array([11, 13, 18], np.float32)
    glow = np.array(accent, np.float32) * 0.10
    img = base + glow * np.exp(-((y - 0.0) ** 2) / 0.02)
    arr = np.repeat(img[:, None, :], W, axis=1) if img.ndim == 2 else np.broadcast_to(img, (H, W, 3))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8).reshape(H, W, 3))


# ---------------------------------------------------------------- audio

def build_audio(tl: dict, lines, voice_times: list[float | None], total: float, out: Path, sounds: bool, music: str | None, music_volume: float):
    n = int((total + 0.5) * SR)
    voice = np.zeros(n, np.float32)
    for line, at in zip(lines, voice_times):
        if line is None or at is None:
            continue
        x = read_wav(line.wav)
        s = int(at * SR)
        voice[s:s + len(x)] += x[: max(0, n - s)]
    fx = sfx.track(tl, n) if sounds else np.zeros(n, np.float32)
    import soundfile as sf

    vpath, fpath = out.with_name("voice.wav"), out.with_name("sfx.wav")
    sf.write(vpath, voice, SR, subtype="PCM_16")
    sf.write(fpath, fx, SR, subtype="PCM_16")
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(vpath), "-i", str(fpath)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", music]
        filt = (f"[0:a]asplit=2[v][sc];[2:a]volume={music_volume},atrim=0:{total + 0.5},afade=t=out:st={max(0, total - 1.5)}:d=1.5[m];"
                "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md];"
                "[v][1:a][md]amix=inputs=3:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        filt = "[0:a][1:a]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    cmd += ["-filter_complex", filt, "-map", "[a]", "-ar", str(SR), "-ac", "2", str(out)]
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- main

def render(rec_dir: Path, sl, lines, out_path: Path, log=print, preview_times: list[float] | None = None):
    tl = json.loads((rec_dir / "timeline.json").read_text())
    win = Window(rec_dir, tl)
    accent = hex_rgb((sl.captions or {}).get("color", "#3dffa2"))
    size, region, cap_y, title_box = layout(sl.format, bool(sl.title))
    W, H = size
    rx0, ry0, rx1, ry1 = region
    rw, rh = rx1 - rx0, ry1 - ry0
    bg = background(size, accent)
    if title_box:
        draw_title(bg, sl.title, title_box, accent)
    elif sl.format == "vertical":
        d = ImageDraw.Draw(bg)
        d.text((W / 2, 120), urlparse_host(sl.url), font=font(44, "Bold", "Inter"), fill=(200, 205, 214), anchor="mm")

    voice_times = [None] * len(sl.shots)
    for i, start, vat, end in tl["shots"]:
        voice_times[i] = vat
    words = []
    for line, at in zip(lines, voice_times):
        if line is not None and at is not None:
            words += [(w, at + s, at + e) for w, s, e in line.words]
    groups = caption_groups(words) if sl.captions else []
    cap_size = 66 if W == 1080 else 72
    total = tl["end"]

    def frame(t: float) -> Image.Image:
        im = bg.copy()
        box = camera(tl, t, (rw, rh), (win.W, win.H))
        view = win.render(t).resize((rw, rh), Image.LANCZOS, box=box)
        im.paste(view, (rx0, ry0))
        if sl.format == "vertical":
            d = ImageDraw.Draw(im)
            d.rectangle([0, ry0 - 3, W, ry0 + 2], fill=(14, 16, 20))
        if groups:
            draw_caption(im, groups, t, cap_y, accent, cap_size)
        return im

    if preview_times is not None:
        return [frame(t) for t in preview_times]

    audio = rec_dir.parent / "mix.wav"
    build_audio(tl, lines, voice_times, total, audio, sl.sounds, sl.music, sl.music_volume)
    n = int(total * FPS)
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-i", str(audio), "-map", "0:v", "-map", "1:a",
                          "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high",
                          "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(out_path)], stdin=subprocess.PIPE)
    assert p.stdin
    for i in range(n):
        p.stdin.write(frame(i / FPS).tobytes())
        if i % (FPS * 5) == 0:
            log(f"  frame {i}/{n}")
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding the video")
    return out_path


def urlparse_host(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url).netloc or url
