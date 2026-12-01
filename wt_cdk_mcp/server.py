"""MCP server for the War Thunder CDK mission editor.

Run:  python -m wt_cdk_mcp.server      (stdio transport)
Env:  WT_DIR  path to the War Thunder install (default: the Steam path)
"""
from __future__ import annotations

import copy
import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import blk, missions as M, schemes

mcp = FastMCP("war-thunder-cdk")


def _err(e: Exception) -> str:
    return f"ERROR: {e}"


# ---- discovery -----------------------------------------------------------------------

@mcp.tool()
def wt_list_catalog(kind: str, filter: str = "") -> list[str]:
    """List valid mission-editor element names. kind: actions | conditions | events | misObjs | units | waypoints.
    filter: case-insensitive substring. These are the ONLY names valid in trigger events/conditions/actions."""
    if kind not in schemes.KINDS:
        return [f"ERROR: kind must be one of {schemes.KINDS}"]
    f = filter.lower()
    return [n for n in schemes.list_names(kind) if f in n.lower()]


@mcp.tool()
def wt_get_scheme(kind: str, name: str) -> dict:
    """Parameters of one action/condition/event/unit type: name, type, default, options, whether optional (extensible)."""
    c = schemes.get_scheme(kind, name)
    if c is None:
        return {"error": f"no {kind} scheme named '{name}'"}
    return {"kind": kind, "name": name, "controls": c}


@mcp.tool()
def wt_list_missions() -> list[str]:
    """List .blk mission files in the game's UserMissions folder (relative paths usable by the other tools)."""
    root = schemes.USER_MISSIONS_DIR
    return sorted(str(p.relative_to(root)) for p in root.rglob("*.blk")) if root.is_dir() else []


@mcp.tool()
def wt_list_levels() -> list[str]:
    """List locations (levels) available: CDK levels plus the game's levels/*.bin. Use as mission_settings.mission.level, e.g. 'levels/bulge.bin'."""
    out = []
    for base, pat in ((schemes.WT_DIR / "levels", "*.bin"), (schemes.WT_DIR / "WarThunderCDK" / "levels", "*.blk")):
        if base.is_dir():
            out += [f"levels/{p.name}" for p in sorted(base.glob(pat))]
    return out


# ---- reading ---------------------------------------------------------------------------

@mcp.tool()
def wt_summarize_mission(path: str) -> dict:
    """High-level summary of a mission: settings, player, units, areas/waypoints, triggers, objectives. path: absolute or relative to UserMissions."""
    try:
        _, tree = M.load(path)
        return M.summarize(tree)
    except Exception as e:
        return {"error": str(e)}


@mcp.tool()
def wt_read_block(path: str, block_path: str = "") -> Any:
    """Read part of a BLK file as JSON. block_path is dotted, e.g. 'mission_settings.mission' or 'triggers.mission_start'. '' = whole file.
    Names are matched first-occurrence; units/areas/triggers are looked up by block name."""
    try:
        _, tree = M.load(path)
        b = blk.find_block(tree, block_path)
        return {"error": f"no block '{block_path}'"} if b is None else blk.to_json(b)
    except Exception as e:
        return {"error": str(e)}


@mcp.tool()
def wt_validate_mission(path: str) -> dict:
    """Check a mission: required settings, player wing exists, duplicate names, every trigger event/condition/action is a real
    type with valid parameters/enum values, and referenced targets exist. Run after every edit."""
    try:
        _, tree = M.load(path)
        return M.validate(tree)
    except Exception as e:
        return {"error": str(e)}


# ---- writing ------------------------------------------------------------------------------
# Every write makes a <file>.bak copy first. Comments in the original file are not preserved.

@mcp.tool()
def wt_new_mission(path: str, name: str, level: str, campaign: str = "western", environment: str = "Day",
                   weather: str = "good", mission_type: str = "singleMission", overwrite: bool = False) -> str:
    """Create an empty mission file. level e.g. 'levels/bulge.bin' (see wt_list_levels). name must be globally unique."""
    try:
        p = M.resolve(path)
        if p.exists() and not overwrite:
            return f"ERROR: {p} exists (pass overwrite=true)"
        M.save(p, M.new_mission(name, level, campaign, environment, weather, mission_type))
        return f"created {p}"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_set_value(path: str, block_path: str, name: str, type: str, value: Any) -> str:
    """Set (or add) one value in a block. type is the BLK type: t=text, i=int, r=real, b=bool, p2/p3=vectors (list), m=matrix.
    Example: block_path='mission_settings.player', name='wing', type='t', value='player'."""
    try:
        p, tree = M.load(path)
        b = blk.find_block(tree, block_path)
        if b is None:
            return f"ERROR: no block '{block_path}'"
        blk.set_value(b, name, type, value)
        M.save(p, tree)
        return f"set {block_path}.{name}:{type}"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_add_block(path: str, parent_path: str, name: str, items: list[dict], replace: bool = False) -> str:
    """Add a block under parent_path. items: [{name,type,value}] for values or {name,block:[...]} for sub-blocks (same shape wt_read_block returns)."""
    try:
        p, tree = M.load(path)
        parent = blk.find_block(tree, parent_path)
        if parent is None:
            return f"ERROR: no block '{parent_path}'"
        existing = [i for i, e in enumerate(parent) if e[0] == "b" and e[1] == name]
        if existing and not replace:
            return f"ERROR: '{name}' already exists in {parent_path} (pass replace=true)"
        for i in reversed(existing):
            del parent[i]
        parent.append(("b", name, blk.from_json(items)))
        M.save(p, tree)
        return f"added {parent_path}.{name}"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_remove(path: str, parent_path: str, name: str) -> str:
    """Remove the first block or value called `name` from parent_path."""
    try:
        p, tree = M.load(path)
        parent = blk.find_block(tree, parent_path)
        if parent is None:
            return f"ERROR: no block '{parent_path}'"
        for i, e in enumerate(parent):
            if e[1] == name:
                del parent[i]
                M.save(p, tree)
                return f"removed {parent_path}.{name}"
        return f"ERROR: '{name}' not found in {parent_path}"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_add_area(path: str, name: str, kind: str, x: float, y: float, z: float, radius: float = 100,
                height: float = 100, length: float = 100, width: float = 100, heading_deg: float = 0) -> str:
    """Add a zone/waypoint to `areas`. kind: Point | Sphere | Cylinder | Box. Coordinates are mission-space metres (x, y=height, z).
    Scale encoding of Sphere/Cylinder/Box follows the editor's convention but should be eyeballed once in the editor."""
    try:
        p, tree = M.load(path)
        areas = M._section(tree, "areas", create=True)
        if name in M.collect_names(tree)["areas"]:
            return f"ERROR: area '{name}' exists"
        areas.append(("b", name, M.make_area(kind, x, y, z, radius, height, length, width, heading_deg)))
        M.save(p, tree)
        return f"added area {name}"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_add_unit(path: str, unit_type: str, name: str, x: float, y: float, z: float, heading_deg: float = 0,
                unit_class: str = "", weapons: str = "", army: int = 1, count: int = 1,
                props: dict | None = None, set_as_player: bool = False) -> str:
    """Add a unit (unit_type from wt_list_catalog('units'), e.g. armada=aircraft, tankModels=ground, ships...). unit_class is the
    vehicle id (e.g. 'p-39n'), weapons the loadout id (e.g. 'p_39_n_default'). props: extra values for the unit's props block
    (name->value; type inferred: bool/int/float/str). set_as_player makes it mission_settings.player.wing."""
    try:
        p, tree = M.load(path)
        units = M._section(tree, "units", create=True)
        if name in M.collect_names(tree)["units"]:
            return f"ERROR: unit '{name}' exists"
        body: blk.Block = [("v", "name", "t", blk.to_raw("t", name)),
                           ("v", "tm", "m", M.make_tm(x, y, z, heading_deg)),
                           ("v", "closed_waypoints", "b", "no")]
        if unit_class:
            body.append(("v", "unit_class", "t", blk.to_raw("t", unit_class)))
        if weapons:
            body.append(("v", "weapons", "t", blk.to_raw("t", weapons)))
        pr: blk.Block = [("v", "army", "i", str(army)), ("v", "count", "i", str(count))]
        for k, v in (props or {}).items():
            t = "b" if isinstance(v, bool) else "i" if isinstance(v, int) else "r" if isinstance(v, float) else "t"
            blk.set_value(pr, k, t, v)
        body += [("b", "props", pr), ("b", "way", [])]
        units.append(("b", unit_type, body))
        if set_as_player:
            ms = blk.find_block(tree, "mission_settings.player")
            if ms is not None:
                blk.set_value(ms, "wing", "t", name)
        M.save(p, tree)
        return f"added {unit_type} '{name}'"
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_add_trigger(path: str, name: str, events: list[dict] | None = None, conditions: list[dict] | None = None,
                   actions: list[dict] | None = None, enabled: bool = True, comments: str = "",
                   actions_type: str = "PERFORM_ONE_BY_ONE", conditions_type: str = "ALL",
                   enable_after_complete: bool = False, replace: bool = False) -> str:
    """Add a trigger. events/conditions/actions are lists of {"type": <catalog name>, "params": {...}}; params are validated against the
    scheme (unknown names / bad enum values are rejected, defaults filled in). If events is empty, periodicEvent(1s) is used.
    Example action: {"type":"missionMarkAsWaypoint","params":{"target":"waypoint01","visible":true,"primary":true}}.
    actions_type: PERFORM_ONE_BY_ONE | PERFORM_ALL ; conditions_type: ALL | ANY."""
    try:
        p, tree = M.load(path)
        trig = M._section(tree, "triggers", create=True)
        existing = [i for i, e in enumerate(trig) if e[0] == "b" and e[1] == name]
        if existing and not replace:
            return f"ERROR: trigger '{name}' exists (pass replace=true)"
        body = M.make_trigger(name, events, conditions, actions, enabled, comments, actions_type, conditions_type, enable_after_complete)
        for i in reversed(existing):
            del trig[i]
        trig.append(("b", name, body))
        M.save(p, tree)
        res = M.validate(tree)
        return json.dumps({"added": name, "validation": res})
    except Exception as e:
        return _err(e)


@mcp.tool()
def wt_add_objective(path: str, objective_id: str, text: str = "", primary: bool = True) -> str:
    """Add a mission objective (abstractMissionObjective) and write its text into the sibling <mission>.csv (the game reads quest text from
    that file; ids are the first column). Completion is done from a trigger with moSetObjectiveStatus (status 2 = completed)."""
    try:
        p, tree = M.load(path)
        mo = M._section(tree, "mission_objectives", create=True)
        if any(e[0] == "b" and e[1] == objective_id for e in mo):
            return f"ERROR: objective '{objective_id}' exists"
        template = None
        sample = schemes.USER_MISSIONS_DIR / "sample01_bulge_simple.blk"
        if sample.is_file():
            st = blk.parse(sample.read_text(encoding="utf-8-sig", errors="replace"))
            tb = blk.find_block(st, "mission_objectives")
            template = next((copy.deepcopy(e[2]) for e in (tb or []) if e[0] == "b"), None)
        body = template if template is not None else [
            ("v", "is_enabled", "b", "yes"), ("v", "comments", "t", '""'),
            ("v", "type", "t", '"abstractMissionObjective"'), ("b", "props", [("v", "isPrimary", "b", "yes")]), ("b", "onSuccess", []), ("b", "onFailed", [])]
        pr = blk.find_block(body, "props")
        if pr is not None:
            blk.set_value(pr, "isPrimary", "b", primary)
        mo.append(("b", objective_id, body))
        M.save(p, tree)
        msg = f"added objective {objective_id}"
        if text:
            csv = p.with_suffix(".csv")
            line = f'"{objective_id}";"{text}"\n'
            old = csv.read_text(encoding="utf-8-sig") if csv.is_file() else ""
            if f'"{objective_id}";' not in old:
                csv.write_text(old + line, encoding="utf-8", newline="\n")
                msg += f" (+ {csv.name})"
        return msg
    except Exception as e:
        return _err(e)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
