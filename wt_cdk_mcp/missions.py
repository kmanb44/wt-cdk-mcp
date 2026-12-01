"""Mission-level logic on top of blk.py + schemes.py (no MCP dependency, so it is testable)."""
from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

from . import blk, schemes


class MissionError(ValueError):
    pass


# ---- file IO -----------------------------------------------------------------

def resolve(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = schemes.USER_MISSIONS_DIR / p
    if p.suffix.lower() != ".blk":
        raise MissionError("only .blk files are supported")
    return p


def load(path: str) -> tuple[Path, blk.Block]:
    p = resolve(path)
    if not p.is_file():
        raise MissionError(f"file not found: {p}")
    return p, blk.parse(p.read_text(encoding="utf-8-sig", errors="replace"))


def save(p: Path, tree: blk.Block, backup: bool = True) -> None:
    if backup and p.is_file():
        shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(blk.serialize(tree) + "\n", encoding="utf-8", newline="\n")


def _section(tree: blk.Block, name: str, create: bool = False) -> blk.Block | None:
    b = blk.find_block(tree, name)
    if b is None and create:
        b = []
        tree.append(("b", name, b))
    return b


# ---- element building from schemes ----------------------------------------------

def build_element(kind: str, type_name: str, params: dict[str, Any] | None) -> tuple[str, blk.Block]:
    """Build an event/condition/action block named `type_name` from its scheme."""
    controls = schemes.get_scheme(kind, type_name)
    if controls is None:
        raise MissionError(f"unknown {kind[:-1]} '{type_name}' (see wt_list_catalog)")
    return type_name, _build_controls(controls, dict(params or {}), f"{kind[:-1]} {type_name}")


def _build_controls(controls: list[dict], params: dict[str, Any], ctx: str) -> blk.Block:
    out: blk.Block = []
    known = {c["name"] for c in controls}
    extra = set(params) - known
    if extra:
        raise MissionError(f"{ctx}: unknown parameter(s) {sorted(extra)}; valid: {sorted(known)}")
    for c in controls:
        name, ctype = c["name"], c["type"]
        if name in params:
            val = params[name]
        elif "def" in c and not c.get("extensible"):
            val = c["def"]
        else:
            continue
        values = val if isinstance(val, list) and ctype not in ("point2", "point3") else [val]
        for v in values:
            if ctype == "group":
                out.append(("b", name, _build_controls(c.get("controls", []), v if isinstance(v, dict) else {}, f"{ctx}.{name}")))
                continue
            if "options" in c and str(v) not in c["options"] and not str(ctype).startswith("var"):
                raise MissionError(f"{ctx}.{name}: '{v}' not in {c['options']}")
            bt = schemes.blk_type_for(ctype)
            out.append(("v", name, bt, blk.to_raw(bt, v)))
    return out


def make_trigger(name: str, events: list[dict] | None, conditions: list[dict] | None,
                 actions: list[dict] | None, enabled: bool = True, comments: str = "",
                 actions_type: str = "PERFORM_ONE_BY_ONE", conditions_type: str = "ALL",
                 enable_after_complete: bool = False) -> blk.Block:
    events = events if events else [{"type": "periodicEvent", "params": {"time": 1}}]
    def group(kind: str, items: list[dict] | None) -> blk.Block:
        res: blk.Block = []
        for it in items or []:
            if isinstance(it, str):
                it = {"type": it}
            n, b = build_element(kind, it["type"], it.get("params"))
            res.append(("b", n, b))
        return res
    props = [("v", "actionsType", "t", f'"{actions_type}"'),
             ("v", "conditionsType", "t", f'"{conditions_type}"'),
             ("v", "enableAfterComplete", "b", blk.to_raw("b", enable_after_complete))]
    return [("v", "is_enabled", "b", blk.to_raw("b", enabled)),
            ("v", "comments", "t", blk.to_raw("t", comments)),
            ("b", "props", props),
            ("b", "events", group("events", events)),
            ("b", "conditions", group("conditions", conditions)),
            ("b", "actions", group("actions", actions))]


# ---- geometry --------------------------------------------------------------------

def make_tm(x: float, y: float, z: float, heading_deg: float = 0.0,
            scale: tuple[float, float, float] = (1, 1, 1)) -> str:
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    sx, sy, sz = scale
    rows = [[round(c * sx, 6), 0, round(s * sx, 6)], [0, sy, 0], [round(-s * sz, 6), 0, round(c * sz, 6)], [x, y, z]]
    return blk.to_raw("m", rows)


def make_area(kind: str, x: float, y: float, z: float, radius: float = 100, height: float = 100,
              length: float = 100, width: float = 100, heading_deg: float = 0) -> blk.Block:
    kind = kind.capitalize()
    if kind == "Point":
        sc = (1, 1, 1)
    elif kind == "Sphere":
        sc = (radius, radius, radius)
    elif kind == "Cylinder":
        sc = (radius, height, radius)
    elif kind == "Box":
        sc = (length, height, width)
    else:
        raise MissionError("area kind must be Point, Sphere, Cylinder or Box")
    return [("v", "type", "t", f'"{kind}"'), ("v", "tm", "m", make_tm(x, y, z, heading_deg, sc)), ("b", "props", [])]


# ---- analysis ----------------------------------------------------------------------

def collect_names(tree: blk.Block) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {"units": set(), "areas": set(), "triggers": set(), "objectives": set()}
    for _, ub in blk.child_blocks(blk.find_block(tree, "units") or []):
        n = blk.get(ub, "name")
        if n:
            names["units"].add(n)
    for n, _ in blk.child_blocks(blk.find_block(tree, "areas") or []):
        names["areas"].add(n)
    for n, _ in blk.child_blocks(blk.find_block(tree, "triggers") or []):
        names["triggers"].add(n)
    for n, _ in blk.child_blocks(blk.find_block(tree, "mission_objectives") or []):
        names["objectives"].add(n)
    return names


def summarize(tree: blk.Block) -> dict:
    ms = blk.find_block(tree, "mission_settings") or []
    m = blk.find_block(ms, "mission") or []
    units = []
    for utype, ub in blk.child_blocks(blk.find_block(tree, "units") or []):
        props = blk.find_block(ub, "props") or []
        tm = blk.get(ub, "tm")
        units.append({"type": utype, "name": blk.get(ub, "name"), "class": blk.get(ub, "unit_class"),
                      "army": blk.get(props, "army"), "count": blk.get(props, "count"),
                      "pos": tm[3] if tm and len(tm) == 4 else None})
    areas = []
    for n, ab in blk.child_blocks(blk.find_block(tree, "areas") or []):
        tm = blk.get(ab, "tm")
        areas.append({"name": n, "type": blk.get(ab, "type"), "pos": tm[3] if tm and len(tm) == 4 else None})
    trig = []
    for n, tb in blk.child_blocks(blk.find_block(tree, "triggers") or []):
        row = {"name": n, "enabled": blk.get(tb, "is_enabled")}
        for part in ("events", "conditions", "actions"):
            row[part] = [e[1] for e in (blk.find_block(tb, part) or []) if e[0] == "b"]
        if row["events"] or row["actions"]:
            trig.append(row)
    objs = [n for n, _ in blk.child_blocks(blk.find_block(tree, "mission_objectives") or [])]
    return {
        "mission": {k: blk.get(m, k) for k in ("name", "level", "type", "restoreType", "campaign", "environment", "weather")},
        "player": {"army": blk.get(blk.find_block(ms, "player") or [], "army"), "wing": blk.get(blk.find_block(ms, "player") or [], "wing")},
        "units": units, "areas": areas, "triggers": trig, "objectives": objs,
    }


TARGET_TYPES = {"target_object", "unit", "area", "unit_or_area", "unit_or_area_squad", "trigger", "misObj", "object_or_text"}


def validate(tree: blk.Block) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    names = collect_names(tree)
    all_targets = set().union(*names.values())
    ms = blk.find_block(tree, "mission_settings")
    if ms is None:
        errors.append("missing mission_settings block")
    else:
        m = blk.find_block(ms, "mission") or []
        for k in ("name", "level", "type"):
            if not blk.get(m, k):
                errors.append(f"mission_settings.mission.{k} is empty")
        wing = blk.get(blk.find_block(ms, "player") or [], "wing")
        if not wing:
            errors.append("mission_settings.player.wing is empty (editor says: Target [unit] '' not found!)")
        elif wing not in names["units"]:
            errors.append(f"player wing '{wing}' is not the name of any unit")
    seen: set[str] = set()
    for _, ub in blk.child_blocks(blk.find_block(tree, "units") or []):
        n = blk.get(ub, "name")
        if n in seen:
            errors.append(f"duplicate unit name '{n}'")
        seen.add(n)
    kinds = {"events": "events", "conditions": "conditions", "actions": "actions"}
    for tname, tb in blk.child_blocks(blk.find_block(tree, "triggers") or []):
        for part, kind in kinds.items():
            for e in blk.find_block(tb, part) or []:
                if e[0] != "b":
                    continue
                ctx = f"trigger '{tname}'.{part}.{e[1]}"
                controls = schemes.get_scheme(kind, e[1])
                if controls is None:
                    errors.append(f"{ctx}: unknown {kind[:-1]} type")
                    continue
                _check_params(controls, e[2], ctx, all_targets, errors, warnings)
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _check_params(controls: list[dict], block: blk.Block, ctx: str, targets: set[str],
                  errors: list[str], warnings: list[str]) -> None:
    by_name = {c["name"]: c for c in controls}
    for e in block:
        if e[0] == "v":
            c = by_name.get(e[1])
            if c is None:
                warnings.append(f"{ctx}: parameter '{e[1]}' is not in the scheme")
                continue
            val = blk.to_py(e[2], e[3])
            if "options" in c and str(val) not in c["options"] and not str(c["type"]).startswith("var"):
                errors.append(f"{ctx}.{e[1]}: '{val}' is not one of {c['options']}")
            if c["type"] in TARGET_TYPES and val and c.get("target_type", "") not in ("var_int", "var_real", "var_string", "var_all", "var_bool", "var_point3"):
                if str(val) not in targets:
                    warnings.append(f"{ctx}.{e[1]}: target '{val}' not found among units/areas/triggers/objectives")
        else:
            c = by_name.get(e[1])
            if c and c.get("controls"):
                _check_params(c["controls"], e[2], f"{ctx}.{e[1]}", targets, errors, warnings)


def new_mission(name: str, level: str, campaign: str = "western", environment: str = "Day",
                weather: str = "good", mtype: str = "singleMission", restore: str = "attempts") -> blk.Block:
    P = lambda *a: a
    return [
        ("v", "selected_tag", "t", '""'),
        ("v", "bin_dump_file", "t", '""'),
        ("b", "mission_settings", [
            ("b", "atmosphere", [("v", "pressure", "r", "760"), ("v", "temperature", "r", "0")]),
            ("b", "stars", [("v", "latitude", "r", "48"), ("v", "longitude", "r", "44"), ("v", "year", "i", "1945"),
                            ("v", "month", "i", "1"), ("v", "day", "i", "1"), ("v", "time", "r", "10")]),
            ("b", "player", [("v", "army", "i", "1"), ("v", "wing", "t", '""')]),
            ("b", "player_teamB", [("v", "army", "i", "2")]),
            ("b", "mission", [
                ("v", "name", "t", blk.to_raw("t", name)), ("v", "level", "t", blk.to_raw("t", level)),
                ("v", "type", "t", blk.to_raw("t", mtype)), ("v", "restoreType", "t", blk.to_raw("t", restore)),
                ("v", "optionalTakeOff", "b", "no"), ("v", "campaign", "t", blk.to_raw("t", campaign)),
                ("v", "environment", "t", blk.to_raw("t", environment)), ("v", "weather", "t", blk.to_raw("t", weather)),
                ("v", "missionDebriefing", "t", '""'), ("v", "missionBriefing", "t", '""'), ("b", "tags", [])]),
            ("b", "cover_points", []),
            ("b", "aiParams", [("v", "aiEffectivenessViscosity", "r", "90"), ("v", "effectivenessDistances", "p2", "2500, 7000")]),
        ]),
        ("b", "imports", []),
        ("b", "triggers", [("v", "isCategory", "b", "yes"), ("v", "is_enabled", "b", "yes")]),
        ("b", "mission_objectives", [("v", "isCategory", "b", "yes"), ("v", "is_enabled", "b", "yes")]),
        ("b", "variables", []), ("b", "dialogs", []), ("b", "airfields", []), ("b", "effects", []),
        ("b", "units", []), ("b", "areas", []),
    ]
