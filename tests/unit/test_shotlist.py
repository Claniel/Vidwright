import json

import pytest

from vidwright.compose import layout
from vidwright.shotlist import ShotListError, default_window, load, parse

BASE = {"url": "https://example.com", "shots": [{"say": "Hello there."}]}


def make(**kw):
    d = json.loads(json.dumps(BASE))
    d.update(kw)
    return d


def test_minimal_shot_list_gets_defaults():
    sl = parse(BASE)
    assert sl.format == "vertical"
    assert sl.size == (1080, 1920)
    assert sl.voice == {"name": "am_michael", "speed": 1.0}
    assert sl.captions == {"color": "#3dffa2"}
    assert sl.shots[0].say == "Hello there."
    assert sl.shots[0].actions == []


def test_plain_strings_are_shots():
    sl = parse(make(shots=["One.", "Two."]))
    assert [s.say for s in sl.shots] == ["One.", "Two."]


def test_actions_are_parsed():
    sl = parse(make(shots=[{"say": "x", "actions": [{"open": "https://a.b/"}, {"click": "#buy", "ms": 500}, {"type": "#q", "text": "hi"},
                                                     {"scroll": 400}, {"keys": "Ctrl+Shift+N", "incognito": True}, {"wait": 1}]}]))
    kinds = [a.kind for a in sl.shots[0].actions]
    assert kinds == ["open", "click", "type", "scroll", "keys", "wait"]
    assert sl.shots[0].actions[1].options == {"ms": 500}
    assert sl.shots[0].actions[4].options == {"incognito": True}


def test_single_action_object_is_allowed():
    sl = parse(make(shots=[{"say": "x", "actions": {"click": "#a"}}]))
    assert sl.shots[0].actions[0].kind == "click"


@pytest.mark.parametrize("data, msg", [
    ({"shots": ["x"]}, "'url' is required"),
    ({"url": "example.com", "shots": ["x"]}, "'url' is required"),
    ({"url": "https://a.b", "shots": []}, "non-empty"),
    ({"url": "https://a.b", "shots": ["x"], "format": "wide"}, "'format'"),
    ({"url": "https://a.b", "shots": [{"say": "x", "actions": [{"tap": "#a"}]}]}, "exactly one action"),
    ({"url": "https://a.b", "shots": [{"say": "x", "actions": [{"click": "#a", "hover": "#b"}]}]}, "exactly one action"),
    ({"url": "https://a.b", "shots": [{"say": "x", "actions": [{"type": "#a"}]}]}, "\"text\""),
    ({"url": "https://a.b", "shots": [{"say": "x", "actions": [{"open": "a.b"}]}]}, "full URL"),
    ({"url": "https://a.b", "shots": [{"say": "x", "actions": [{"click": 5}]}]}, "CSS selector"),
    ({"url": "https://a.b", "shots": [{"sya": "x"}]}, "unknown field"),
    ({"url": "https://a.b", "shots": [{"say": "x", "focus": 3}]}, "'focus'"),
    ({"url": "https://a.b", "shots": ["x"], "window": {"width": 50}}, "between 320"),
])
def test_errors_are_readable(data, msg):
    with pytest.raises(ShotListError, match=msg):
        parse(data)


def test_voice_and_captions_can_be_turned_off():
    sl = parse(make(voice=False, captions=False))
    assert sl.voice is None and sl.captions is None


def test_missing_music_file_is_reported(tmp_path):
    with pytest.raises(ShotListError, match="music"):
        parse(make(music="nope.mp3"), tmp_path)


@pytest.mark.parametrize("fmt", ["vertical", "square", "landscape"])
@pytest.mark.parametrize("title", [True, False])
def test_default_window_matches_the_screen_area(fmt, title):
    w = default_window(fmt, title)
    _, (x0, y0, x1, y1), _, _ = layout(fmt, title)
    assert abs(w["width"] / (w["height"] + 84) - (x1 - x0) / (y1 - y0)) < 0.01


def test_load_json_file_with_line_numbers(tmp_path):
    p = tmp_path / "shots.json"
    p.write_text('{"url": "https://a.b", "shots": [}')
    with pytest.raises(ShotListError, match="line 1"):
        load(p)


def test_load_yaml(tmp_path):
    pytest.importorskip("yaml")
    p = tmp_path / "shots.yaml"
    p.write_text("url: https://a.b\nshots:\n  - say: Hi\n    actions:\n      - click: '#go'\n")
    sl = load(p)
    assert sl.shots[0].actions[0].target == "#go"
