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
    body = _build_controls(controls, dict(params or {}), f"{kind[:-1]} {type_name}")
    if type_name == "missionMarkAsRespawnPoint":
        have = {e[1] for e in body}
        # team=Both is used by ExploreCargoPort (a real working server mission), but my own Both point once gave
        # "No respawn base to start" (cause unknown: maybe off-map zone). A/B points per team are the proven-safe choice.
        for n, t, v in RESPAWN_FLAGS:
            if n not in have:
                body.insert(1, ("v", n, t, v))
        if not any(e[1] == "team" for e in body):
            raise MissionError("missionMarkAsRespawnPoint: team is required ('A', 'B' or 'Both')")
    return type_name, body


def _build_controls(controls: list[dict], params: dict[str, Any], ctx: str) -> blk.Block:
    out: blk.Block = []
    # `set` controls are only editor UI groups: the game files store their children FLAT (e.g. unitSetProperties writes
    # `cannotShoot:b=yes` / `isImmortal:b=yes` directly in the action). Children can be passed flat or inside a dict named after the set.
    set_children = {ch["name"] for c in controls if c["type"] == "set" for ch in c.get("controls", [])}
    known = {c["name"] for c in controls} | set_children
    extra = set(params) - known
    if extra:
        raise MissionError(f"{ctx}: unknown parameter(s) {sorted(extra)}; valid: {sorted(known)}")
    for c in controls:
        name, ctype = c["name"], c["type"]
        if ctype == "set":
            sub = dict(params[name]) if isinstance(params.get(name), dict) else {}
            sub.update({ch["name"]: params[ch["name"]] for ch in c.get("controls", []) if ch["name"] in params})
            if sub:
                out.extend(_build_flat(c.get("controls", []), sub, f"{ctx}.{name}"))
            continue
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


def _build_flat(controls: list[dict], params: dict[str, Any], ctx: str) -> blk.Block:
    """Emit only the explicitly given children of a `set` group, flat (no defaults filled in)."""
    out: blk.Block = []
    seen: set[str] = set()
    for c in controls:
        n = c["name"]
        if n not in params or n in seen:
            continue
        seen.add(n)
        if "options" in c and str(params[n]) not in c["options"]:
            raise MissionError(f"{ctx}.{n}: '{params[n]}' not in {c['options']}")
        bt = schemes.blk_type_for(c["type"])
        out.append(("v", n, bt, blk.to_raw(bt, params[n])))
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


LOC_HEADER = "<ID|readonly|noverify>;<English>;<Russian>;<Comments>"


def write_loc(mission_path: Path, key: str, text: str, tree: blk.Block | None = None, overwrite: bool = False) -> str:
    """Write a localisation line to `usr_<mission file stem>.csv` next to the mission (the file name and header the game's
    sample missions use; a plain `<mission>.csv` is NOT picked up, which shows raw ids / blank text in game).
    Also makes sure the mission title keys `missions/<name>`, `/objective` exist. Returns the csv file name."""
    csv = mission_path.with_name("usr_" + mission_path.stem + ".csv")
    lines = csv.read_text(encoding="utf-8-sig").splitlines() if csv.is_file() else [LOC_HEADER]
    have = {ln.split(";", 1)[0].strip('"') for ln in lines}

    def add(k: str, v: str) -> None:
        if k not in have:
            lines.append(f'"{k}";"{v}";"{v}";')
            have.add(k)
    mname = None
    if tree is not None:
        mname = blk.get(blk.find_block(tree, "mission_settings.mission") or [], "name")
    if mname:
        add(f"missions/{mname}", mname)
        add(f"missions/{mname}/objective", mname)
    if overwrite:
        lines = [ln for ln in lines if ln.split(";", 1)[0].strip('"') != key]
        have.discard(key)
    add(key, text)
    csv.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return csv.name


# fields the editor always writes for a respawn point (see PVP_TankPolygon_v1.blk); omitting them is not what the game was tested with
RESPAWN_FLAGS = [("spawnEffect", "b", "no"), ("isStrictSpawn", "b", "no"), ("isAirfield", "b", "no"), ("isUnit", "b", "no"),
                 ("useExisting", "b", "no"), ("removeAreas", "b", "no"), ("canSpawnOnNeutral", "b", "no"), ("offset", "p3", "0, 0, 0")]


def make_squad(name: str, members: list[str], x: float, y: float, z: float) -> blk.Block:
    """Body of an `area_squad` / `squad` unit: a named group whose props repeat `squad_members:t=...`.
    Respawn points target an area_squad of spawn zones (missionMarkAsRespawnPoint target=<squad>)."""
    return [("v", "name", "t", blk.to_raw("t", name)),
            ("v", "tm", "m", make_tm(x, y, z)),
            ("b", "props", [("v", "squad_members", "t", blk.to_raw("t", m)) for m in members])]


def add_player_wings(tree: blk.Block, per_type: int = 16, x: float = 0, y: float = 800, z: float = 0,
                     squad_name: str = "PlayerSquad", plane_class: str = "a-20g") -> list[str]:
    """Create the per-team player wing slots the way ExploreCargoPort does: tank wings (tankModels/aaa_dummy) and plane wings
    (armada) for team A (atank_NN/aplane_NN, army 2) and team B (btank_NN/bplane_NN, army 1), list them in
    mission_settings.player / player_teamB, and group ALL of them in one squad (default `PlayerSquad`) so triggers can use
    `object=PlayerSquad` + `useForTriggerFiltered` to act on whichever players satisfy a condition (in an area, etc.)."""
    units = _section(tree, "units", create=True)
    ms = _section(tree, "mission_settings", create=True)
    names: list[str] = []
    for team, army, block in (("a", 2, "player"), ("b", 1, "player_teamB")):
        blk_p = blk.find_block(ms, block)
        if blk_p is None:
            blk_p = []
            ms.append(("b", block, blk_p))
        blk_p[:] = [e for e in blk_p if not (e[0] == "v" and e[1] == "wing")]
        for kind, utype, cls in (("tank", "tankModels", "aaa_dummy"), ("plane", "armada", plane_class)):
            for i in range(1, per_type + 1):
                n = f"{team}{kind}_{i:02d}"
                props: blk.Block = [("v", "army", "i", str(army)), ("v", "count", "i", "1")]
                body: blk.Block = [("v", "name", "t", blk.to_raw("t", n)),
                                   ("v", "tm", "m", make_tm(x, y if kind == "plane" else 0, z)),
                                   ("v", "unit_class", "t", blk.to_raw("t", cls)),
                                   ("v", "closed_waypoints", "b", "no"),
                                   ("b", "props", props), ("b", "way", [])]
                units.append(("b", utype, body))
                blk_p.append(("v", "wing", "t", blk.to_raw("t", n)))
                names.append(n)
    units.append(("b", "squad", make_squad(squad_name, names, x, y, z)))
    return names


MP_DEFAULTS = {"gt_mp_solo": True, "allowEmptyTeams": True, "allowedKillStreaks": True,
               "useTankBots": False, "randomSpawnTeams": False, "openDiffLevels": True}


def configure_multiplayer(tree: blk.Block, time_limit_min: int = 0, score_limit: int = 0, min_rank: int = 1,
                          max_rank: int = 25, difficulty: str = "arcade", air: bool = True, tanks: bool = True,
                          ships: bool = False, chapter: str = "air_ground_battles") -> None:
    """Turn a mission into a custom-battle/PvP one (mirrors PVP_TankPolygon_v1.blk). time_limit_min/score_limit 0 = effectively endless."""
    ms = _section(tree, "mission_settings", create=True)
    m = blk.find_block(ms, "mission")
    if m is None:
        raise MissionError("mission_settings.mission missing")
    for k, v in MP_DEFAULTS.items():
        blk.set_value(m, k, "b", v)
    blk.set_value(m, "chapter", "t", chapter)
    blk.set_value(m, "timeLimit", "i", time_limit_min if time_limit_min else 100000)
    score = score_limit if score_limit else 100000
    blk.set_value(m, "scoreLimit", "i", score)
    blk.set_value(m, "difficulty", "t", difficulty)
    blk.set_value(m, "deathPenaltyMul", "r", 1.0)
    # The game reads the ticket/score limit from the NESTED mission_settings.mission.mission block (see PVP_TankPolygon_v1.blk);
    # without it tickets showed as tiny in game.
    m[:] = [e for e in m if not (e[0] == "b" and e[1] in ("ranks", "allowedUnitTypes", "mission"))]
    m.append(("b", "mission", [("v", "difficulty", "t", blk.to_raw("t", difficulty)),
                               ("v", "useAlternativeMapCoord", "b", "yes"),
                               ("v", "scoreLimit", "i", str(score)),
                               ("v", "randomSpawnTeams", "b", "no"),
                               ("v", "remapAiTankModels", "b", "yes")]))
    m.append(("b", "ranks", [("v", "min", "i", str(min_rank)), ("v", "max", "i", str(max_rank))]))
    m.append(("b", "allowedUnitTypes", [("v", "isAirplanesAllowed", "b", blk.to_raw("b", air)),
                                        ("v", "isTanksAllowed", "b", blk.to_raw("b", tanks)),
                                        ("v", "isShipsAllowed", "b", blk.to_raw("b", ships))]))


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


TARGET_TYPES = {"target_object", "unit", "area", "unit_or_area", "unit_or_area_squad", "trigger", "misObj"}  # object_or_text is free text (e.g. missionHint loc key), not a target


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
    for utype, ub in blk.child_blocks(blk.find_block(tree, "units") or []):
        if utype in ("area_squad", "squad"):
            for e in blk.find_block(ub, "props") or []:
                if e[0] == "v" and e[1] == "squad_members" and blk.to_py(e[2], e[3]) not in all_targets:
                    warnings.append(f"squad '{blk.get(ub, 'name')}': member '{blk.to_py(e[2], e[3])}' not found")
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
    for c in controls:  # children of `set` groups are stored flat
        if c["type"] == "set":
            for ch in c.get("controls", []):
                by_name.setdefault(ch["name"], ch)
    for e in block:
        if e[0] == "v":
            c = by_name.get(e[1])
            if c is None and e[1] == "spawnEffect":
                continue  # written by the editor itself but missing from the scheme
            if c is None:
                warnings.append(f"{ctx}: parameter '{e[1]}' is not in the scheme")
                continue
            val = blk.to_py(e[2], e[3])
            if "options" in c and str(val) not in c["options"] and not str(c["type"]).startswith("var"):
                errors.append(f"{ctx}.{e[1]}: '{val}' is not one of {c['options']}")
            if c.get("hints") and str(val) not in c["hints"]:
                warnings.append(f"{ctx}.{e[1]}: '{val}' is not a known value (known: {c['hints'][:8]}...)")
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
