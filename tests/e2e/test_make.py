"""End to end: shot list -> real browser recording -> mp4. Needs ffmpeg and Playwright Chromium.

Voice is off by default (no model download). Set VIDWRIGHT_E2E_VOICE=1 to test the voice too.
"""

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from vidwright.cli import main

SITE = (Path(__file__).parent / "site" / "index.html").resolve().as_uri()


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def frame_at(path, t, w, h):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3)


def shot_list(voice):
    return {
        "url": SITE,
        "title": "My *tiny* todo app",
        "format": "vertical",
        "voice": {"name": "af_heart"} if voice else False,
        "shots": [
            {"say": "This is the smallest todo app ever.", "actions": [{"open": SITE, "ms": 20}]},
            {"say": "I type a task.", "actions": [{"type": "#new", "text": "Ship the video", "ms": 40}], "min_duration": 1.5},
            {"say": "Click add, and there it is.", "actions": [{"click": "#go"}], "focus": "#list"},
            {"say": "Private window, fresh start.", "actions": [{"keys": "Ctrl+Shift+N", "incognito": True, "ms": 600}, {"open": SITE, "ms": 10}]},
            {"say": "Stats live down here.", "actions": [{"scroll": "#stats", "ms": 500}], "focus": "#count", "min_duration": 1.5},
        ],
    }


@pytest.mark.parametrize("voice", [False, pytest.param(True, marks=pytest.mark.skipif(not os.environ.get("VIDWRIGHT_E2E_VOICE"), reason="voice test is opt-in"))])
def test_make_renders_a_vertical_video(tmp_path, voice):
    shots = tmp_path / "shots.json"
    shots.write_text(json.dumps(shot_list(voice)))
    out = tmp_path / "demo.mp4"
    assert main(["make", str(shots), "-o", str(out)]) == 0
    info = probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    duration = float(info["format"]["duration"])
    assert 7 < duration < 40

    tl = json.loads((tmp_path / "shots.vidwright" / "rec" / "timeline.json").read_text())
    assert len(tl["shots"]) == 5
    assert tl["clicks"], "the add button click is logged"
    assert any(row[3] for row in tl["tabs"]), "the private window is marked"
    assert len({p for _, p in tl["pages"]}) == 2

    # after the click the new task is on the page: the list area is not blank
    t_click = tl["shots"][2][1] + 1.2
    img = frame_at(out, t_click, 1080, 1920)
    assert img[400:].std() > 10

    assert main(["preview", str(shots), "-o", str(tmp_path / "p.png")]) == 0
    assert (tmp_path / "p.png").stat().st_size > 10_000


def test_bad_shot_list_gives_exit_code_2(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"url": SITE, "shots": [{"say": "x", "actions": [{"clik": "#go"}]}]}))
    assert main(["make", str(p)]) == 2
    assert "exactly one action" in capsys.readouterr().out
