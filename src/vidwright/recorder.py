"""Records the website like a screen share.

The page itself is recorded natively through the Chrome DevTools screencast, so any
site works (no iframes). The browser frame, the cursor, clicks and keyboard hints are
logged here and drawn later by the compositor.
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .shotlist import ShotList

CHROME_H = 84  # tab strip + toolbar, CSS pixels
OMNIBOX = (128, 46, 0, 32)  # x, y, width (0 = to the right edge minus 140), height

SIMULATE_KEYS = {"platform", "timezone", "locale", "cores", "memory", "battery", "charging", "storage", "gpu", "geolocation", "color_scheme"}

SMOOTH_SCROLL = """([el, y, ms]) => new Promise(done => {
  const box = el || document.scrollingElement || document.documentElement;
  const start = el ? el.scrollTop : scrollY, t0 = performance.now();
  const step = t => { const p = Math.min(1, (t - t0) / ms), e = p < .5 ? 2*p*p : 1 - (-2*p + 2) ** 2 / 2, v = start + (y - start) * e;
    if (el) el.scrollTop = v; else scrollTo({ top: v, behavior: 'instant' });
    p < 1 ? requestAnimationFrame(step) : done(); };
  requestAnimationFrame(step); })"""

SCROLL_TARGET = """([sel, offset]) => {
  const el = document.querySelector(sel); if (!el) return null;
  let box = el.parentElement;
  while (box && box !== document.body) { const s = getComputedStyle(box);
    if (/(auto|scroll)/.test(s.overflowY) && box.scrollHeight > box.clientHeight + 4) break; box = box.parentElement; }
  if (!box || box === document.body) { const top = el.getBoundingClientRect().top + scrollY - offset;
    return { inner: false, y: Math.max(0, Math.min(top, document.documentElement.scrollHeight - innerHeight)) }; }
  return { inner: true, y: el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - offset }; }"""

SCROLLER_OF = """(sel) => { const el = document.querySelector(sel); let box = el && el.parentElement;
  while (box && box !== document.body) { const s = getComputedStyle(box);
    if (/(auto|scroll)/.test(s.overflowY) && box.scrollHeight > box.clientHeight + 4) return box; box = box.parentElement; }
  return null; }"""

PAGE_INFO = """() => { const l = document.querySelector("link[rel~='icon']"); return { title: document.title,
  icon: l ? l.href : new URL('/favicon.ico', location.href).href }; }"""

# favicon rasterized inside the page (works for .ico, .png and .svg; never blocks the recording)
ICON_JS = """async (href) => { const img = new Image();
  const ok = await new Promise(r => { img.onload = () => r(true); img.onerror = () => r(false); setTimeout(() => r(false), 2500); img.src = href; });
  if (!ok || !img.naturalWidth) return '';
  const c = document.createElement('canvas'); c.width = c.height = 64; c.getContext('2d').drawImage(img, 0, 0, 64, 64);
  try { return c.toDataURL('image/png').split(',')[1]; } catch (e) { return ''; } }"""

PLATFORMS = {
    "Windows": ("Windows NT 10.0; Win64; x64", "Win32", "15.0.0", "x86"),
    "macOS": ("Macintosh; Intel Mac OS X 10_15_7", "MacIntel", "14.6.1", "arm"),
    "Linux": ("X11; Linux x86_64", "Linux x86_64", "6.8.0", "x86"),
    "Chrome OS": ("X11; CrOS x86_64 14541.0.0", "Linux x86_64", "14541.0.0", "x86"),
}


def ua_override(version: str, platform: str) -> dict:
    """A normal Chrome identity (no 'HeadlessChrome'), for the given platform."""
    import platform as _pf

    if platform not in PLATFORMS:
        platform = {"Darwin": "macOS", "Windows": "Windows"}.get(_pf.system(), "Linux")
    ua_os, nav_platform, pver, arch = PLATFORMS[platform]
    major = version.split(".")[0]
    brands = [{"brand": "Google Chrome", "version": major}, {"brand": "Chromium", "version": major}, {"brand": "Not_A Brand", "version": "24"}]
    full = [{"brand": b["brand"], "version": version if b["brand"] != "Not_A Brand" else "24.0.0.0"} for b in brands]
    return {"userAgent": f"Mozilla/5.0 ({ua_os}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36",
            "platform": nav_platform,
            "userAgentMetadata": {"brands": brands, "fullVersionList": full, "fullVersion": version, "platform": platform,
                                  "platformVersion": pver, "architecture": arch, "model": "", "mobile": False, "bitness": "64", "wow64": False}}


def simulate_script(sim: dict) -> str:
    """Init script that fakes device data, so videos never show your real machine."""
    js = []
    if "cores" in sim:
        js.append(f"Object.defineProperty(navigator, 'hardwareConcurrency', {{ get: () => {int(sim['cores'])} }});")
    if "memory" in sim:
        js.append(f"Object.defineProperty(navigator, 'deviceMemory', {{ get: () => {int(sim['memory'])} }});")
    if "battery" in sim:
        level = float(sim["battery"]) / (100 if float(sim["battery"]) > 1 else 1)
        charging = "true" if sim.get("charging") else "false"
        js.append(f"navigator.getBattery = async () => ({{ level: {level}, charging: {charging}, chargingTime: Infinity, "
                  f"dischargingTime: 9000, addEventListener() {{}}, removeEventListener() {{}} }});")
    if "storage" in sim:
        quota = int(float(sim["storage"]) * 1e9)
        js.append(f"if (navigator.storage) navigator.storage.estimate = async () => ({{ quota: {quota}, usage: 0, usageDetails: {{}} }});")
    if "gpu" in sim:
        gpu = json.dumps(str(sim["gpu"]))
        js.append("for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) { if (!C) continue;"
                  " const g = C.prototype.getParameter; C.prototype.getParameter = function (p) {"
                  f" if (p === 37446) return {gpu}; if (p === 37445) return 'Google Inc.'; return g.call(this, p); }}; }}")
    return "\n".join(js)


def display_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme == "file":
        return url
    path = "" if u.path in ("", "/") and not u.query else u.path + (("?" + u.query) if u.query else "")
    return u.netloc + path


class Recorder:
    def __init__(self, sl: ShotList, durations: list[float], out_dir: Path, chromium: str | None = None, log=print):
        self.sl, self.durations, self.out, self.log = sl, durations, out_dir, log
        self.chromium = chromium
        self.vw, self.vh = int(sl.window["width"]), int(sl.window["height"])
        self.scale = float(sl.window.get("scale", 1.5))
        self.frame = bool(sl.window.get("frame", True))
        self.top = CHROME_H if self.frame else 0
        self.frames: list[tuple[float, bytes, int]] = []
        self.tl = {"cursor": [], "clicks": [], "typing": [], "keys": [], "address": [], "tabs": [], "focus": [], "shots": [], "presses": [], "pages": []}
        self.cur = [self.vw * 0.62, self.top + self.vh * 0.55]
        self.page_id = 0
        self.t0 = 0.0
        self.icons: dict[str, str] = {}
        self.pending: list = []

    # ---------- helpers ----------
    def now(self) -> float:
        return time.time() - self.t0

    def log_cursor(self):
        self.tl["cursor"].append([round(self.now(), 4), round(self.cur[0], 1), round(self.cur[1], 1)])

    async def move(self, x: float, y: float, ms: int = 600, real: bool = True):
        """Ease the cursor to window coordinates (x, y); real mouse events inside the page."""
        sx, sy = self.cur
        dist = math.hypot(x - sx, y - sy)
        ms = int(max(180, min(ms, 250 + dist * 0.9)))
        steps = max(6, ms // 16)
        t_start = time.time()
        for i in range(1, steps + 1):
            p = i / steps
            e = p * p * (3 - 2 * p)
            self.cur = [sx + (x - sx) * e, sy + (y - sy) * e]
            self.log_cursor()
            if real and self.cur[1] >= self.top:
                try:
                    await self.page.mouse.move(self.cur[0], self.cur[1] - self.top)
                except Exception:
                    pass
            delay = t_start + ms / 1000 * p - time.time()
            if delay > 0:
                await asyncio.sleep(delay)

    async def rect(self, sel: str):
        el = self.page.locator(sel).first
        await el.wait_for(state="attached", timeout=10000)
        b = await el.bounding_box()
        if not b:
            raise RuntimeError(f"element {sel!r} is not visible")
        return b["x"], b["y"] + self.top, b["width"], b["height"]

    async def content_rect(self, sel: str):
        """Box of what is actually drawn inside an element (a wide block with short text -> the text)."""
        x, y, w, h = await self.rect(sel)
        r = await self.page.evaluate("""(s) => { const e = document.querySelector(s), g = document.createRange(); g.selectNodeContents(e);
            const b = g.getBoundingClientRect(); return b.width ? [b.left, b.top, b.width, b.height] : null; }""", sel)
        if r and r[2] < w * 0.75:
            return r[0], r[1] + self.top, r[2], r[3]
        return x, y, w, h

    async def in_view(self, sel: str):
        x, y, w, h = await self.rect(sel)
        if y < self.top or y + min(h, self.vh * 0.6) > self.top + self.vh:
            await self.scroll(sel, 120, 900)

    def focus(self, cx, cy, size):
        self.tl["focus"].append([round(self.now(), 4), round(cx, 1), round(cy, 1), round(size, 1)])

    async def apply_focus(self, f):
        if f is None:
            return
        if f == "page":
            self.focus(self.vw / 2, self.top + self.vh / 2, max(self.vw, self.vh))
        elif f == "address":
            self.focus(self.vw * 0.32, self.top / 2 + 30, max(420, self.vw * 0.5))
        elif isinstance(f, dict):
            self.focus(f["x"], f["y"] + self.top, f["size"])
        else:
            await self.in_view(f)
            x, y, w, h = await self.content_rect(f)
            self.focus(x + w / 2, y + h / 2, max(380, w + 80, h + 80))

    async def scroll(self, target, offset=100, ms=900):
        if isinstance(target, (int, float)):
            await self.page.evaluate(SMOOTH_SCROLL, [None, float(target), ms])
            return
        info = await self.page.evaluate(SCROLL_TARGET, [target, offset])
        if info is None:
            raise RuntimeError(f"scroll target {target!r} not found")
        box = await self.page.evaluate_handle(SCROLLER_OF, target) if info["inner"] else None
        await self.page.evaluate(SMOOTH_SCROLL, [box, info["y"], ms])

    async def page_info(self):
        try:
            info = await self.page.evaluate(PAGE_INFO)
        except Exception:
            return
        row = [round(self.now(), 4), info.get("title") or display_url(self.page.url), self.icons.get(info.get("icon", ""), ""), self.incognito]
        self.tl["tabs"].append(row)
        if self.frame and info.get("icon") and not row[2]:
            page = self.page

            async def fetch_icon():
                try:
                    row[2] = await page.evaluate(ICON_JS, info["icon"])
                    self.icons[info["icon"]] = row[2]
                except Exception:
                    pass
            self.pending.append(asyncio.ensure_future(fetch_icon()))

    # ---------- screencast ----------
    async def attach(self, page):
        self.page = page
        self.page_id += 1
        pid = self.page_id
        self.tl["pages"].append([round(self.now(), 4) if self.t0 else 0.0, pid])
        cdp = await self.ctx.new_cdp_session(page)

        async def on_frame(ev):
            self.frames.append((ev["metadata"]["timestamp"], base64.b64decode(ev["data"]), pid))
            try:
                await cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            except Exception:
                pass

        cdp.on("Page.screencastFrame", lambda ev: asyncio.ensure_future(on_frame(ev)))
        await cdp.send("Emulation.setUserAgentOverride", ua_override(self.browser.version, (self.sl.simulate or {}).get("platform", "")))
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                                "maxWidth": int(self.vw * self.scale), "maxHeight": int(self.vh * self.scale)})
        self.cdp = cdp

    async def new_context(self, incognito: bool):
        sim = self.sl.simulate or {}
        opts: dict[str, Any] = dict(viewport={"width": self.vw, "height": self.vh}, device_scale_factor=self.scale,
                    locale=sim.get("locale", "en-US"))
        if sim.get("timezone"):
            opts["timezone_id"] = sim["timezone"]
        if sim.get("color_scheme"):
            opts["color_scheme"] = sim["color_scheme"]
        if sim.get("geolocation"):
            opts["geolocation"] = sim["geolocation"]
            opts["permissions"] = ["geolocation"]
        ctx = await self.browser.new_context(**opts)
        script = simulate_script(sim)
        if script:
            await ctx.add_init_script(script)
        self.ctx, self.incognito = ctx, incognito
        page = await ctx.new_page()
        bg = "#35363a" if incognito else "#202124"
        await page.set_content(f"<html><body style='margin:0;background:{bg}'></body></html>")
        await self.attach(page)
        return page

    # ---------- actions ----------
    async def act(self, a):
        k, t, o = a.kind, a.target, a.options
        if k == "open":
            if self.frame and o.get("type", True):
                await self.apply_focus("address")
                await self.move(220, 62, 650, real=False)
                self.tl["clicks"].append(round(self.now(), 4))
                text = display_url(t)
                ms = int(o.get("ms", 55))
                self.tl["address"].append([round(self.now(), 4), "", "focus"])
                await asyncio.sleep(0.15)
                self.tl["typing"].append([round(self.now(), 4), len(text), ms, "address"])
                for i in range(1, len(text) + 1):
                    self.tl["address"].append([round(self.now(), 4), text[:i], "typing"])
                    await asyncio.sleep(ms / 1000)
                await asyncio.sleep(0.2)
                self.tl["presses"].append(round(self.now(), 4))
            await self.page.goto(t, wait_until="load", timeout=60000)
            self.tl["address"].append([round(self.now(), 4), display_url(self.page.url), "url"])
            await self.apply_focus("page")
            await asyncio.sleep(0.4)
            await self.page_info()
            if o.get("wait_for"):
                await self.page.wait_for_selector(o["wait_for"], timeout=30000)
        elif k in ("click", "hover"):
            await self.in_view(t)
            x, y, w, h = await self.rect(t)
            if o.get("zoom", True):
                self.focus(x + w / 2, y + h / 2, max(520, w + 240, h + 240))
            await self.move(x + w / 2, y + h / 2, int(o.get("ms", 700)))
            if k == "click":
                self.tl["clicks"].append(round(self.now(), 4))
                await self.page.mouse.down()
                await asyncio.sleep(0.06)
                await self.page.mouse.up()
                await asyncio.sleep(0.35)
                if self.page.url != (self.tl["address"][-1][1] if self.tl["address"] else ""):
                    self.tl["address"].append([round(self.now(), 4), display_url(self.page.url), "url"])
                    await self.page_info()
            else:
                await asyncio.sleep(0.4)
        elif k == "type":
            await self.in_view(t)
            x, y, w, h = await self.rect(t)
            if o.get("zoom", True):
                self.focus(x + w / 2, y + h / 2, max(520, w + 160, h + 160))
            await self.move(x + min(w / 2, 40), y + h / 2, 650)
            self.tl["clicks"].append(round(self.now(), 4))
            await self.page.locator(t).first.click()
            ms = int(o.get("ms", 70))
            self.tl["typing"].append([round(self.now(), 4), len(o["text"]), ms, "page"])
            await self.page.keyboard.type(str(o["text"]), delay=ms)
        elif k == "press":
            self.tl["presses"].append(round(self.now(), 4))
            await self.page.keyboard.press(str(t))
            await asyncio.sleep(0.3)
        elif k == "scroll":
            await self.scroll(t, float(o.get("offset", 100)), int(o.get("ms", 850)))
        elif k == "select":
            await self.in_view(t)
            x, y, w, h = await self.rect(t)
            await self.move(x + 2, y + min(h, 24) / 2, 500)
            await self.page.evaluate("""(s) => { const e = document.querySelector(s), r = document.createRange(); r.selectNodeContents(e);
                const g = getSelection(); g.removeAllRanges(); g.addRange(r); }""", t)
            await self.move(x + w - 4, y + h - 6, 450)
        elif k == "keys":
            ms = int(o.get("ms", 900))
            self.tl["keys"].append([round(self.now(), 4), t, ms])
            await self.apply_focus("page")
            if o.get("copy"):
                await self.page.evaluate("() => document.dispatchEvent(new Event('copy'))")
            await asyncio.sleep(min(ms, 700) / 1000)
            if o.get("incognito"):
                old = self.ctx
                await self.new_context(incognito=True)
                self.tl["address"].append([round(self.now(), 4), "", "empty"])
                self.tl["tabs"].append([round(self.now(), 4), "New Incognito Tab", "", True])
                await asyncio.sleep(0.5)
                asyncio.ensure_future(old.close())
        elif k == "wait":
            if isinstance(t, (int, float)):
                await asyncio.sleep(float(t))
            else:
                await self.page.wait_for_selector(t, timeout=int(o.get("timeout", 30)) * 1000)
        elif k == "js":
            await self.page.evaluate(t)

    # ---------- main ----------
    async def run(self):
        from playwright.async_api import async_playwright

        self.out.mkdir(parents=True, exist_ok=True)
        args = ["--hide-scrollbars", f"--force-device-scale-factor={self.scale}", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"]
        async with async_playwright() as p:
            self.browser = await p.chromium.launch(executable_path=self.chromium, args=args)
            page = await self.new_context(incognito=False)
            first_open = next((a for s in self.sl.shots for a in s.actions if a.kind == "open"), None)
            # warm up DNS, TLS and the cache off camera, so the first load on video is quick like on a real machine
            try:
                warm = await self.ctx.new_page()
                await warm.goto(first_open.target if first_open else self.sl.url, wait_until="load", timeout=60000)
                await warm.close()
            except Exception as e:
                self.log(f"  warm-up failed ({e.__class__.__name__}), recording anyway")
            if first_open is None:
                await page.goto(self.sl.url, wait_until="load", timeout=60000)
            self.tl["address"].append([0.0, display_url(self.sl.url) if first_open is None else "", "url" if first_open is None else "empty"])
            await asyncio.sleep(0.6)
            self.t0 = time.time()
            if first_open is None:
                await self.page_info()
            else:
                self.tl["tabs"].append([0.0, "New Tab", "", False])
            self.log_cursor()
            self.focus(self.vw / 2, self.top + self.vh / 2, max(self.vw, self.vh))
            for i, shot in enumerate(self.sl.shots):
                start = self.now()
                dur = self.durations[i] or 0.0
                voice_at = None if shot.say_after else start + 0.15
                if shot.focus and not shot.actions:
                    await self.apply_focus(shot.focus)
                for a in shot.actions:
                    await self.act(a)
                if shot.actions:
                    await self.apply_focus(shot.focus)
                if shot.say_after:
                    voice_at = self.now() + 0.1
                end = max(start + shot.min_duration, (voice_at + dur + shot.hold) if dur else self.now() + shot.hold)
                wait = end - self.now()
                if wait > 0:
                    await asyncio.sleep(wait)
                self.tl["shots"].append([i, round(start, 4), round(voice_at, 4) if dur else None, round(self.now(), 4)])
            end_t = self.now() + 0.2
            await asyncio.sleep(0.3)
            if self.pending:
                await asyncio.wait(self.pending, timeout=3)
            await self.cdp.send("Page.stopScreencast")
            await self.browser.close()

        frames = sorted(self.frames, key=lambda f: f[0])
        start_epoch = self.t0
        before = [f for f in frames if f[0] < start_epoch]
        kept = ([(start_epoch, before[-1][1], before[-1][2])] if before else []) + [f for f in frames if f[0] >= start_epoch]
        index = []
        for n, (ts, data, pid) in enumerate(kept):
            name = f"f{n:05d}.jpg"
            (self.out / name).write_bytes(data)
            index.append([round(ts - start_epoch, 4), name, pid])
        tl = dict(self.tl, frames=index, end=round(end_t, 4), viewport=[self.vw, self.vh], scale=self.scale, top=self.top, frame=self.frame)
        (self.out / "timeline.json").write_text(json.dumps(tl))
        return tl


def record(sl: ShotList, durations: list[float], out_dir: Path, chromium: str | None = None, log=print) -> dict:
    return asyncio.run(Recorder(sl, durations, out_dir, chromium, log).run())
