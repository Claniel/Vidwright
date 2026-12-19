"""Shot list: the plain JSON (or YAML) file that describes a video.

A shot list is what you (or Claude) write. Vidwright turns it into a video:

    {
      "url": "https://example.com",
      "title": "This site knows too much",
      "format": "vertical",
      "voice": {"name": "am_michael"},
      "shots": [
        {"say": "Watch what happens when I open it.", "actions": [{"open": "https://example.com"}], "focus": "page"},
        {"say": "It already knows my city.", "actions": [{"scroll": "#location"}], "focus": "#location"}
      ]
    }

Everything except ``url`` and ``shots`` is optional.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMATS = {
    "vertical": (1080, 1920),
    "square": (1080, 1080),
    "landscape": (1920, 1080),
}

ACTIONS = {
    "open": "Go to a URL. In the browser frame the address is typed first, like a real person would.",
    "click": "Move the cursor to an element and click it.",
    "hover": "Move the cursor over an element.",
    "type": "Click an input and type text into it. Needs 'text'.",
    "press": "Press a key in the page, for example 'Enter'.",
    "scroll": "Smoothly scroll to an element (CSS selector) or to a pixel offset (number).",
    "select": "Highlight the text of an element, as if dragged with the mouse.",
    "keys": "Show a keyboard shortcut on screen, for example 'Ctrl+C'. Add \"incognito\": true to open a fresh private window.",
    "wait": "Wait for a number of seconds or until a CSS selector appears.",
    "js": "Run a JavaScript snippet in the page (your own pages only).",
}


class ShotListError(ValueError):
    """The shot list is not valid. The message says what to fix."""


@dataclass
class Action:
    kind: str
    target: Any
    options: dict = field(default_factory=dict)


@dataclass
class Shot:
    say: str = ""
    actions: list[Action] = field(default_factory=list)
    focus: Any = None            # CSS selector, "page", "address", or {"x","y","size"} in page pixels
    hold: float = 0.6            # extra seconds after the voice line ends
    say_after: bool = False      # start speaking after the actions finish (good for reveals)
    min_duration: float = 1.2


@dataclass
class ShotList:
    url: str
    shots: list[Shot]
    title: str = ""
    format: str = "vertical"
    window: dict = field(default_factory=lambda: default_window("vertical", False))
    voice: dict | None = field(default_factory=lambda: {"name": "am_michael", "speed": 1.0})
    captions: dict | None = field(default_factory=lambda: {"color": "#3dffa2"})
    sounds: bool = True
    music: str | None = None
    music_volume: float = 0.12
    simulate: dict | None = None   # fake device data, see recorder.SIMULATE_KEYS
    base_dir: Path = Path(".")

    @property
    def size(self) -> tuple[int, int]:
        return FORMATS[self.format]


def default_window(fmt: str, has_title: bool) -> dict:
    """Browser window size whose shape matches the screen area of the format, so 'page' shows the full width."""
    from .compose import layout

    _, (x0, y0, x1, y1), _, _ = layout(fmt, has_title)
    width = {"vertical": 900, "square": 1200, "landscape": 1440}[fmt]
    height = int(round(width * (y1 - y0) / (x1 - x0))) - 84
    return {"width": width, "height": height, "scale": 1.5, "frame": True}


def _parse_action(raw: Any, where: str) -> Action:
    if not isinstance(raw, dict) or not raw:
        raise ShotListError(f"{where}: an action must be an object like {{\"click\": \"#buy\"}}")
    kinds = [k for k in raw if k in ACTIONS]
    if len(kinds) != 1:
        known = ", ".join(sorted(ACTIONS))
        raise ShotListError(f"{where}: use exactly one action key out of: {known}. Got: {', '.join(raw)}")
    kind = kinds[0]
    target = raw[kind]
    options = {k: v for k, v in raw.items() if k != kind}
    if kind in ("click", "hover", "select") and not isinstance(target, str):
        raise ShotListError(f"{where}: '{kind}' needs a CSS selector string")
    if kind == "type":
        if not isinstance(target, str) or "text" not in options:
            raise ShotListError(f"{where}: 'type' needs a selector and a \"text\" field")
    if kind == "scroll" and not isinstance(target, (str, int, float)):
        raise ShotListError(f"{where}: 'scroll' needs a selector or a number of pixels")
    if kind == "wait" and not isinstance(target, (str, int, float)):
        raise ShotListError(f"{where}: 'wait' needs seconds or a selector")
    if kind == "open" and not (isinstance(target, str) and re.match(r"^(https?|file)://", target)):
        raise ShotListError(f"{where}: 'open' needs a full URL starting with http://, https:// or file://")
    if kind == "keys" and not isinstance(target, str):
        raise ShotListError(f"{where}: 'keys' needs a string like \"Ctrl+Shift+N\"")
    return Action(kind, target, options)


def _parse_focus(raw: Any, where: str) -> Any:
    if raw is None or isinstance(raw, str):
        return raw
    if isinstance(raw, dict) and {"x", "y"} <= set(raw):
        return {"x": float(raw["x"]), "y": float(raw["y"]), "size": float(raw.get("size", 600))}
    raise ShotListError(f"{where}: 'focus' must be a CSS selector, \"page\", \"address\" or {{\"x\", \"y\", \"size\"}}")


def parse(data: dict, base_dir: Path | str = ".") -> ShotList:
    """Check a shot list and fill in defaults. Raises ShotListError with a readable message."""
    if not isinstance(data, dict):
        raise ShotListError("the shot list must be a JSON object")
    url = data.get("url")
    if not isinstance(url, str) or not re.match(r"^(https?|file)://", url):
        raise ShotListError("'url' is required and must start with http://, https:// or file://")
    shots_raw = data.get("shots")
    if not isinstance(shots_raw, list) or not shots_raw:
        raise ShotListError("'shots' must be a non-empty list")
    fmt = data.get("format", "vertical")
    if fmt not in FORMATS:
        raise ShotListError(f"'format' must be one of: {', '.join(FORMATS)}")

    shots = []
    for i, s in enumerate(shots_raw, 1):
        where = f"shot {i}"
        if isinstance(s, str):
            s = {"say": s}
        if not isinstance(s, dict):
            raise ShotListError(f"{where}: must be an object or a line of text")
        unknown = set(s) - {"say", "actions", "focus", "hold", "say_after", "min_duration", "note"}
        if unknown:
            raise ShotListError(f"{where}: unknown field(s): {', '.join(sorted(unknown))}")
        actions = s.get("actions", [])
        if isinstance(actions, dict):
            actions = [actions]
        shots.append(Shot(
            say=str(s.get("say", "")).strip(),
            actions=[_parse_action(a, f"{where}, action {j}") for j, a in enumerate(actions, 1)],
            focus=_parse_focus(s.get("focus"), where),
            hold=float(s.get("hold", 0.6)),
            say_after=bool(s.get("say_after", False)),
            min_duration=float(s.get("min_duration", 1.2)),
        ))

    window = default_window(fmt, bool(data.get("title")))
    window.update(data.get("window") or {})
    if not (320 <= int(window["width"]) <= 2560 and 320 <= int(window["height"]) <= 2560):
        raise ShotListError("'window' width and height must be between 320 and 2560")

    voice = data.get("voice", {"name": "am_michael"})
    if voice is True:
        voice = {}
    if voice:
        voice = {"name": "am_michael", "speed": 1.0, **voice}
    captions = data.get("captions", {})
    if captions is True:
        captions = {}
    if captions is not False and captions is not None:
        captions = {"color": "#3dffa2", **captions}
    else:
        captions = None

    base = Path(base_dir)
    for key in ("music",):
        p = data.get(key)
        if p and not (base / p).exists():
            raise ShotListError(f"'{key}' file not found: {p}")

    return ShotList(
        url=url, shots=shots, title=str(data.get("title", "")), format=fmt, window=window,
        voice=voice or None, captions=captions, sounds=bool(data.get("sounds", True)),
        music=str(base / data["music"]) if data.get("music") else None,
        music_volume=float(data.get("music_volume", 0.12)),
        simulate=data.get("simulate"), base_dir=base,
    )


def load(path: str | Path) -> ShotList:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml  # type: ignore
        except ImportError as e:
            raise ShotListError("YAML shot lists need PyYAML: pip install pyyaml (or use JSON)") from e
        data = yaml.safe_load(text)
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ShotListError(f"{path.name} is not valid JSON: line {e.lineno}, column {e.colno}: {e.msg}") from e
    return parse(data, path.parent)
