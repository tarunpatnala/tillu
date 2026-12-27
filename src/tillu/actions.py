"""The actions a model may take, the JSON schema that forces it to write one, and the parser."""

from __future__ import annotations

from dataclasses import dataclass

from . import longtext
from .keys import parse_combo

GRID = {"type": "integer", "minimum": 0, "maximum": 1000}


def _str(limit: int) -> dict:
    return {"type": "string", "maxLength": limit}


_ARGS: dict[str, dict] = {
    "click": {"target": _str(80), "x": GRID, "y": GRID},
    "double_click": {"target": _str(80), "x": GRID, "y": GRID},
    "right_click": {"target": _str(80), "x": GRID, "y": GRID},
    "type": {"target": _str(80), "x": GRID, "y": GRID, "text": _str(2000), "replace": {"type": "boolean"},
             "enter": {"type": "boolean"}},
    "press": {"keys": _str(40)},
    "scroll": {"x": GRID, "y": GRID, "direction": {"type": "string", "enum": ["up", "down", "left", "right"]}},
    "drag": {"target": _str(80), "x": GRID, "y": GRID, "to_x": GRID, "to_y": GRID},
    "open_app": {"name": _str(60)},
    "quit_app": {"name": _str(60)},
    "open_url": {"url": _str(500)},
    "wait": {},
    "ask": {"question": _str(200)},
    "done": {"answer": _str(600)},
}


def _variant(name: str, args: dict) -> dict:
    props = {"thought": _str(200), "action": {"const": name}, **args}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


ACT_SCHEMA = {"anyOf": [_variant(n, a) for n, a in _ARGS.items()]}
MERGE_SCHEMA = {"type": "object", "properties": {"request": _str(400)}, "required": ["request"],
                "additionalProperties": False}


def pick_schema(names: list[str]) -> dict:
    return {"type": "object", "properties": {"app": {"enum": names}}, "required": ["app"], "additionalProperties": False}


GUIDE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": _str(600),
        "marks": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "properties": {"label": _str(60), "x": GRID, "y": GRID},
            "required": ["label", "x", "y"], "additionalProperties": False}},
    },
    "required": ["answer", "marks"], "additionalProperties": False,
}


@dataclass
class Action:
    kind: str
    thought: str = ""
    target: str = ""
    x: int = 0
    y: int = 0
    to_x: int = 0
    to_y: int = 0
    text: str = ""
    enter: bool = False
    replace: bool = False
    here: bool = False  # for type: at the cursor, where a text field has the focus already
    browser: str = ""  # for open_url: "" is the usual one
    keys: tuple[str, ...] = ()
    direction: str = "down"
    shown: str = ""  # what it does, for a web address that Tillu made up itself and for "system"

    @property
    def points(self) -> bool:
        return self.kind in {"click", "double_click", "right_click", "type", "drag", "scroll"}

    def describe(self, brief: bool = False) -> str:
        k, t = self.kind, self.target or "the screen"
        text = longtext.brief(self.text) if brief else self.text
        where = "" if self.here and not self.target else f" in {t}"
        return {
            "click": f"Click {t}", "double_click": f"Double-click {t}", "right_click": f"Right-click {t}",
            "type": (f"Change {t} to “{text}”" if self.replace else f"Type “{text}”{where}")
                    + (" and press Return" if self.enter else ""),
            "press": "Press " + "+".join(self.keys), "scroll": f"Scroll {self.direction}", "drag": f"Drag {t}",
            "open_app": f"Open {self.text}", "quit_app": f"Quit {self.text or 'this app'}",
            "open_url": self.shown or f"Open {self.text}", "wait": "Wait",
            "system": self.shown,  # only `quick.match` makes these, so the model cannot
            "ask": self.text, "done": self.text,
        }[k]

    def signature(self) -> tuple:
        """Equal for the same action aimed at about the same place."""
        return (self.kind, self.x // 15, self.y // 15, self.text, self.keys, self.direction, self.enter, self.replace)


def parse(raw: dict) -> Action:
    """Check a reply even though the schema constrained it: a server may ignore `format`."""
    kind = raw.get("action")
    if kind not in _ARGS:
        raise ValueError(f"unknown action {kind!r}")
    missing = [a for a, spec in _ARGS[kind].items() if a not in raw and spec["type"] != "boolean"]  # booleans are optional
    if missing:
        raise ValueError(f"{kind} needs {', '.join(missing)}")
    a = Action(kind, thought=str(raw.get("thought", "")).strip(), target=str(raw.get("target", "")).strip())
    for name in ("x", "y", "to_x", "to_y"):
        if name in _ARGS[kind]:
            v = raw[name]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1000:
                raise ValueError(f"{name} must be 0 to 1000, got {v!r}")
            setattr(a, name, round(v))
    if kind == "press":
        a.keys = tuple(parse_combo(str(raw["keys"])))
        if not a.keys:
            raise ValueError("press needs a key")
    a.enter = bool(raw.get("enter", False))
    a.replace = bool(raw.get("replace", False))
    a.direction = str(raw.get("direction", "down"))
    for name in ("text", "name", "url", "question", "answer"):
        if name in _ARGS[kind]:
            a.text = str(raw[name])
    return a
