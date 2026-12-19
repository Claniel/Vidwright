"""vidwright command line.

  vidwright doctor                 check ffmpeg, the browser and the voice model
  vidwright inspect URL            outline of a page with ready-to-use CSS selectors
  vidwright voices                 list the free voices
  vidwright make shots.json        shot list -> finished video
  vidwright preview shots.json     contact sheet of the last render (one picture per shot)
  vidwright transcribe video.mp4   words with timestamps (for picking short clips)
  vidwright shorts video.mp4 clips.json   cut vertical shorts with captions
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import __version__


def log(msg: str):
    print(msg, flush=True)


def _work_dir(shots: Path) -> Path:
    return shots.with_suffix("").parent / (shots.stem + ".vidwright")


def cmd_doctor(args) -> int:
    ok = True
    if shutil.which("ffmpeg"):
        v = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.split("\n")[0]
        log(f"ok   ffmpeg: {v}")
    else:
        ok = False
        log("MISSING ffmpeg: install it (macOS: brew install ffmpeg, Ubuntu: sudo apt install ffmpeg, Windows: winget install ffmpeg)")
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            path = args.chromium or p.chromium.executable_path
            if not Path(path).exists():
                raise FileNotFoundError(path)
        log(f"ok   browser: {path}")
    except Exception:
        ok = False
        log("MISSING browser: run  python -m playwright install chromium")
    try:
        import kokoro_onnx  # noqa: F401

        log("ok   voice engine: kokoro-onnx")
        if args.download:
            from .voice import ensure_model

            ensure_model(log)
            log("ok   voice model downloaded")
    except ImportError:
        ok = False
        log("MISSING voice engine: pip install kokoro-onnx")
    try:
        import faster_whisper  # noqa: F401

        log("ok   captions timing: faster-whisper")
    except ImportError:
        log("note captions timing: faster-whisper not installed, captions use estimated timing")
    log("All set." if ok else "Fix the lines marked MISSING, then run vidwright doctor again.")
    return 0 if ok else 1


INSPECT_JS = r"""() => {
  const sel = el => {
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id) && document.querySelectorAll('#' + el.id).length === 1) return '#' + el.id;
    for (const a of ['data-testid', 'data-test', 'data-id', 'name', 'aria-label']) {
      const v = el.getAttribute(a);
      if (v && v.length < 60) { const s = `${el.tagName.toLowerCase()}[${a}="${v.replace(/"/g, '\\"')}"]`; if (document.querySelectorAll(s).length === 1) return s; }
    }
    const parts = []; let e = el;
    while (e && e.nodeType === 1 && e !== document.body && parts.length < 5) {
      if (e.id && /^[A-Za-z][\w-]*$/.test(e.id)) { parts.unshift('#' + e.id); break; }
      let p = e.tagName.toLowerCase(); const sib = e.parentElement ? [...e.parentElement.children].filter(c => c.tagName === e.tagName) : [];
      if (sib.length > 1) p += `:nth-of-type(${sib.indexOf(e) + 1})`;
      parts.unshift(p); e = e.parentElement;
    }
    return parts.join(' > ');
  };
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = el => (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 90);
  const box = el => { const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)]; };
  const pick = (q, kind) => [...document.querySelectorAll(q)].filter(vis).slice(0, 40).map(el => ({ kind, text: txt(el), selector: sel(el), box: box(el) })).filter(x => x.text || kind === 'input');
  return { title: document.title, url: location.href, height: document.documentElement.scrollHeight,
    headings: pick('h1, h2, h3', 'heading'), buttons: pick('button, [role=button], a.btn, a.button, input[type=submit]', 'button'),
    links: pick('nav a, header a', 'link'), inputs: pick('input:not([type=hidden]), textarea, select', 'input'),
    sections: [...document.querySelectorAll('section[id], [id]')].filter(vis).filter(e => e.getBoundingClientRect().height > 120).slice(0, 25).map(el => ({ kind: 'section', selector: '#' + el.id, text: txt(el).slice(0, 60), box: box(el) })) };
}"""


def cmd_inspect(args) -> int:
    from playwright.sync_api import sync_playwright

    out = Path(args.out or "vidwright-inspect")
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chromium, args=["--hide-scrollbars", "--enable-unsafe-swiftshader"])
        page = b.new_page(viewport={"width": args.width, "height": args.height})
        page.goto(args.url, wait_until="load", timeout=60000)
        page.wait_for_timeout(1500)
        info = page.evaluate(INSPECT_JS)
        page.screenshot(path=str(out / "viewport.png"))
        page.screenshot(path=str(out / "full.png"), full_page=True)
        b.close()
    (out / "outline.json").write_text(json.dumps(info, indent=1))
    log(f"# {info['title']}\n{info['url']}  (page height {info['height']}px at {args.width}x{args.height})\n")
    for group in ("headings", "buttons", "inputs", "sections", "links"):
        rows = info[group]
        if rows:
            log(f"## {group}")
            for r in rows[:25]:
                log(f"- {r['text'][:70]!r:<60} {r['selector']}   y={r['box'][1]}")
            log("")
    log(f"Screenshots: {out / 'viewport.png'} and {out / 'full.png'} (look at them before writing shots)")
    return 0


def cmd_voices(args) -> int:
    from .voice import list_voices

    vs = list_voices()
    log("Free Kokoro voices (af/am = American female/male, bf/bm = British; other prefixes are other languages):")
    log(", ".join(vs))
    if args.sample:
        from .voice import SR, speak
        import soundfile as sf

        sf.write(args.sample, speak("Hi! This is how I sound. Pretty good for a free voice, right?", args.voice), SR)
        log(f"Sample saved: {args.sample}")
    return 0


def _make(shots: Path, out: Path, chromium: str | None) -> Path:
    from . import compose, recorder, shotlist, voice

    sl = shotlist.load(shots)
    work = _work_dir(shots)
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    lines = [None] * len(sl.shots)
    if sl.voice:
        log("1/3 voice-over")
        lines = voice.make_lines([s.say for s in sl.shots], sl.voice, work / "voice", log)
    else:
        log("1/3 voice-over: off")
    durations = [(ln.duration if ln else 0.0) for ln in lines]
    log("2/3 recording the website")
    rec = work / "rec"
    if rec.exists():
        shutil.rmtree(rec)
    recorder.record(sl, durations, rec, chromium, log)
    log("3/3 putting it together")
    compose.render(rec, sl, lines, out, log)
    (work / "last.json").write_text(json.dumps({"out": str(out.resolve()), "seconds": round(time.time() - t0, 1)}))
    return out


def cmd_make(args) -> int:
    from .shotlist import ShotListError

    shots = Path(args.shots)
    out = Path(args.out or shots.with_suffix(".mp4"))
    try:
        _make(shots, out, args.chromium)
    except ShotListError as e:
        log(f"Shot list problem: {e}")
        return 2
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    log(f"Done: {out}  ({float(dur or 0):.1f} s)")
    log(f"Check it: vidwright preview {shots}")
    return 0


def cmd_preview(args) -> int:
    from PIL import Image, ImageDraw

    from . import compose, shotlist, voice

    shots = Path(args.shots)
    sl = shotlist.load(shots)
    work = _work_dir(shots)
    tl = json.loads((work / "rec" / "timeline.json").read_text())
    lines = voice.make_lines([s.say for s in sl.shots], sl.voice, work / "voice", log) if sl.voice else [None] * len(sl.shots)
    times = []
    for i, start, vat, end in tl["shots"]:
        times.append(min(end - 0.05, (vat + lines[i].duration * 0.7) if (vat is not None and lines[i]) else (start + end) / 2))
    frames = compose.render(work / "rec", sl, lines, Path("unused.mp4"), log, preview_times=times)
    th_w = 270 if sl.format == "vertical" else 360
    th_h = int(th_w * frames[0].height / frames[0].width)
    cols = min(len(frames), 5)
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * th_w, rows * (th_h + 26)), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for k, im in enumerate(frames):
        x, y = (k % cols) * th_w, (k // cols) * (th_h + 26)
        sheet.paste(im.resize((th_w, th_h)), (x, y + 26))
        d.text((x + 6, y + 5), f"shot {k + 1} @ {times[k]:.1f}s", fill=(220, 220, 220))
    out = Path(args.out or work / "preview.png")
    sheet.save(out)
    log(f"Contact sheet: {out}")
    return 0


def cmd_transcribe(args) -> int:
    from .shorts import transcribe

    out = Path(args.out or Path(args.video).with_suffix(".words.json"))
    data = transcribe(Path(args.video), args.model, args.language, log)
    out.write_text(json.dumps(data, indent=0))
    log(f"Transcript: {out}  ({len(data['segments'])} sentences). Pick clips and write them to clips.json")
    return 0


def cmd_shorts(args) -> int:
    from .shorts import make_shorts

    outs = make_shorts(Path(args.video), Path(args.clips), Path(args.out or "shorts"), Path(args.words) if args.words else None,
                       args.color, log)
    for o in outs:
        log(f"  {o}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vidwright", description="Turn any website into a launch video. Free, local, no account.")
    ap.add_argument("--version", action="version", version=f"vidwright {__version__}")
    ap.add_argument("--chromium", help="path to a Chromium/Chrome binary (default: the Playwright one)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="check that everything is installed")
    p.add_argument("--download", action="store_true", help="also download the voice model now")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("inspect", help="list headings, buttons and sections of a page with CSS selectors")
    p.add_argument("url")
    p.add_argument("--out", help="folder for outline.json and screenshots (default: vidwright-inspect)")
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--height", type=int, default=1040)
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser("voices", help="list free voices")
    p.add_argument("--sample", help="save a sample .wav of --voice")
    p.add_argument("--voice", default="am_michael")
    p.set_defaults(fn=cmd_voices)

    p = sub.add_parser("make", help="make the video from a shot list")
    p.add_argument("shots")
    p.add_argument("-o", "--out")
    p.set_defaults(fn=cmd_make)

    p = sub.add_parser("preview", help="contact sheet of the last render, one frame per shot")
    p.add_argument("shots")
    p.add_argument("-o", "--out")
    p.set_defaults(fn=cmd_preview)

    p = sub.add_parser("transcribe", help="words with timestamps from a long video")
    p.add_argument("video")
    p.add_argument("-o", "--out")
    p.add_argument("--model", default="small", help="Whisper model: tiny, base, small, medium (default small)")
    p.add_argument("--language", default=None)
    p.set_defaults(fn=cmd_transcribe)

    p = sub.add_parser("shorts", help="cut vertical shorts with captions from a long video")
    p.add_argument("video")
    p.add_argument("clips", help='JSON list: [{"start": 12.5, "end": 41, "title": "..."}]')
    p.add_argument("-o", "--out", help="output folder (default: shorts)")
    p.add_argument("--words", help="transcript from vidwright transcribe (default: <video>.words.json)")
    p.add_argument("--color", default="#3dffa2")
    p.set_defaults(fn=cmd_shorts)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
