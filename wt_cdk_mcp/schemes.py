"""Reads the War Thunder mission editor's *.scheme.nut files (the definitions of valid
events / conditions / actions / units / waypoints) into plain Python data."""
from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_WT = r"C:\Program Files (x86)\Steam\steamapps\common\War Thunder"
WT_DIR = Path(os.environ.get("WT_DIR") or DEFAULT_WT)  # `or`: a plugin setting left blank arrives as ""
MISSIONS_SCHEME_DIR = WT_DIR / "WarThunderCDK" / "dagor_cdk" / "windows-x86_64" / "plugins" / "daEditorX" / "missions"
USER_MISSIONS_DIR = WT_DIR / "UserMissions"

KINDS = ("actions", "conditions", "events", "misObjs", "units", "waypoints")
# mission-file block name for each kind inside a trigger
TRIGGER_BLOCK = {"actions": "actions", "conditions": "conditions", "events": "events"}

# scheme control type -> BLK value type
BLK_TYPE = {
    "bool": "b", "var_bool": "b",
    "real": "r", "ranged_real": "r", "var_real": "r",
    "int": "i", "ranged_int": "i", "enum_int": "i", "var_int": "i",
    "point2": "p2", "point3": "p3", "var_point3": "p3",
}


def blk_type_for(control_type: str) -> str:
    return BLK_TYPE.get(control_type, "t")


def _match_close(text: str, start: int, open_c: str, close_c: str) -> int:
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return i
    return len(text) - 1


def _split_objects(body: str) -> list[str]:
    out, i = [], 0
    while i < len(body):
        if body[i] == "{":
            j = _match_close(body, i, "{", "}")
            out.append(body[i + 1 : j])
            i = j + 1
        else:
            i += 1
    return out


def _parse_control(obj: str) -> dict:
    ctl: dict = {}
    m = re.search(r'\bcontrols\s*=\s*\[', obj)
    head = obj[: m.start()] if m else obj
    nm = re.search(r'\bname\s*=\s*"([^"]*)"', head)
    ty = re.search(r'\btype\s*=\s*"([^"]*)"', head)
    ctl["name"] = nm.group(1) if nm else ""
    ctl["type"] = ty.group(1) if ty else ""
    tt = re.search(r'\btarget_type\s*=\s*"([^"]*)"', head)
    if tt:
        ctl["target_type"] = tt.group(1)
    opts = re.search(r'\boptions\s*=\s*\[([^\]]*)\]', head)
    if opts:
        ctl["options"] = [o.strip().strip('"') for o in opts.group(1).split(",") if o.strip()]
    d = re.search(r'\bdef\s*=\s*("([^"]*)"|[^\s,}\]]+)', head)
    if d:
        v = d.group(2) if d.group(2) is not None else d.group(1)
        if d.group(2) is None:
            if v in ("true", "false"):
                v = v == "true"
            else:
                try:
                    v = float(v) if "." in v else int(v)
                except ValueError:
                    pass
        ctl["def"] = v
    ctl["extensible"] = bool(re.search(r'\bextensible\s*=\s*true', head))
    ic = re.search(r'\bitemsCount\s*=\s*\[\s*(\d+)\s*,\s*(\d+)\s*\]', head)
    if ic:
        ctl["items"] = [int(ic.group(1)), int(ic.group(2))]
    if m:
        lb = obj.index("[", m.start())
        rb = _match_close(obj, lb, "[", "]")
        ctl["controls"] = [_parse_control(o) for o in _split_objects(obj[lb + 1 : rb])]
    return ctl


def parse_scheme_text(text: str) -> list[dict]:
    text = re.sub(r"//[^\n]*", "", text)
    m = re.search(r'\bcontrols\s*=\s*\[', text)
    if not m:
        return []
    lb = text.index("[", m.start())
    rb = _match_close(text, lb, "[", "]")
    return [_parse_control(o) for o in _split_objects(text[lb + 1 : rb])]


_cache: dict[tuple[str, str], list[dict]] = {}


def list_names(kind: str) -> list[str]:
    d = MISSIONS_SCHEME_DIR / kind
    if not d.is_dir():
        return []
    return sorted(p.name[: -len(".scheme.nut")] for p in d.glob("*.scheme.nut"))


def get_scheme(kind: str, name: str) -> list[dict] | None:
    key = (kind, name)
    if key not in _cache:
        p = MISSIONS_SCHEME_DIR / kind / f"{name}.scheme.nut"
        if not p.is_file():
            return None
        raw = p.read_text(encoding="utf-8", errors="replace")
        controls = parse_scheme_text(raw)
        hints = parse_hints(raw)
        for c in controls:
            if c["name"] in hints and "options" not in c:
                c["hints"] = hints[c["name"]]
        _cache[key] = controls
    return _cache[key]


def parse_hints(text: str) -> dict[str, list[str]]:
    """Some free-text controls (e.g. playerControls.control) keep their valid values in a trailing
    `/* options=[ ... ] */` comment. Return {control name: [values]} so they can be shown to the model."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r'\{\s*name\s*=\s*"([^"]+)"[^{}]*\}\s*/\*\s*options\s*=\s*\[(.*?)\]\s*\*/', text, re.S):
        body = re.sub(r"//[^\n]*", "", m.group(2))
        out[m.group(1)] = list(dict.fromkeys(re.findall(r'"([^"]+)"', body)))
    return out
