"""Whole-mission recipes built from the server tools. Proven in a live custom battle on levels/avg_container_port.bin.

build_custom_battle: a 24/7 PvP mission with PvP tank/air/heli spawns per team, a "chill" spawn zone far away where weapons are disabled
(and per-player enter/leave messages), infinite ammo outside the chill zone, and decorative always-visible objectives.
All patterns come from ExploreCargoPort (a working server mission) and in-game testing - see SKILL.md.
"""
from __future__ import annotations

from typing import Any


def build_custom_battle(path: str, name: str, level: str, text: str, pvp_center: tuple[float, float] = (0, 0),
                        pvp_spread: float = 700, chill_center: tuple[float, float] = (-15000, 15000),
                        chill_radius: float = 25333, marker_points: list[tuple[float, float]] | None = None,
                        score_limit: int = 50000, ground_y: float = 5, air_y: float = 600, heli_y: float = 200,
                        battle_size: float = 90000, wings_per_type: int = 16) -> list[str]:
    """Create the mission at `path`. `text` is the server tag shown as objectives/briefing (e.g. 'discord.gg/xyz').
    Coordinates are guesses (tools cannot read terrain): ground_y/positions should be verified in the editor. Returns a log."""
    from . import server as S

    log: list[str] = []

    def ok(r: Any) -> Any:
        log.append(str(r)[:200])
        if str(r).startswith("ERROR"):
            raise RuntimeError(f"{r}\n" + "\n".join(log[-5:]))
        return r

    px, pz = pvp_center
    cx, cz = chill_center
    ok(S.wt_new_mission(path, name, level, campaign="UserMissions", overwrite=True))
    ok(S.wt_add_player_wings(path, wings_per_type, "PlayerSquad"))
    ok(S.wt_set_value(path, "mission_settings.player", "army", "i", 1))
    ok(S.wt_set_value(path, "mission_settings.player_teamB", "army", "i", 2))
    ok(S.wt_configure_multiplayer(path, 0, score_limit, 1, 25, "arcade", True, True, False))

    def zones(prefix: str, x: float, z: float, n: int = 8, step: float = 22, axis: str = "z") -> list[str]:
        out = []
        for i in range(n):
            off = (i - (n - 1) / 2) * step
            nm = f"{prefix}_{i + 1:02d}"
            ok(S.wt_add_area(path, nm, "Sphere", x if axis == "z" else x + off, ground_y, z + off if axis == "z" else z, radius=8))
            out.append(nm)
        return out

    a = zones("pvp_A_tank", px - pvp_spread, pz)
    b = zones("pvp_B_tank", px + pvp_spread, pz)
    for nm, x in (("pvp_A_air", px - pvp_spread - 200), ("pvp_B_air", px + pvp_spread + 200)):
        ok(S.wt_add_area(path, nm, "Sphere", x, air_y, pz, radius=50))
    # SEPARATE spawn zones/squads per team: two respawn points sharing one squad left team A without a chill spawn.
    ca = zones("chill_A_tank", cx - 150, cz, axis="x")
    cb = zones("chill_B_tank", cx + 150, cz, axis="x")
    ok(S.wt_add_area(path, "chill_A_air", "Sphere", cx - 150, air_y, cz, radius=50))
    ok(S.wt_add_area(path, "chill_B_air", "Sphere", cx + 150, air_y, cz, radius=50))
    # Helicopters spawn in the air (like ExploreCargoPort's HelicopterSpawn spheres), low and offset from the plane spawns.
    helis = (("pvp_A_heli", px - pvp_spread - 100, pz + 300), ("pvp_B_heli", px + pvp_spread + 100, pz + 300),
             ("chill_A_heli", cx - 150, cz + 300), ("chill_B_heli", cx + 150, cz + 300))
    for nm, x, z in helis:
        ok(S.wt_add_area(path, nm, "Sphere", x, heli_y, z, radius=50))
    ok(S.wt_add_area(path, "chill_zone", "Sphere", cx, ground_y, cz, radius=chill_radius))
    ok(S.wt_add_area(path, "battle_area", "Box", 0, 500, 0, length=battle_size, height=15000, width=battle_size))
    for nm, mem, x, y, z in (("pvp_A_tank_grp", a, px - pvp_spread, ground_y, pz), ("pvp_B_tank_grp", b, px + pvp_spread, ground_y, pz),
                             ("pvp_A_air_grp", ["pvp_A_air"], px - pvp_spread - 200, air_y, pz),
                             ("pvp_B_air_grp", ["pvp_B_air"], px + pvp_spread + 200, air_y, pz),
                             ("chill_A_tank_grp", ca, cx - 150, ground_y, cz), ("chill_B_tank_grp", cb, cx + 150, ground_y, cz),
                             ("chill_A_air_grp", ["chill_A_air"], cx - 150, air_y, cz), ("chill_B_air_grp", ["chill_B_air"], cx + 150, air_y, cz)):
        ok(S.wt_add_squad(path, nm, mem, x=x, y=y, z=z))
    for nm, x, z in helis:
        ok(S.wt_add_squad(path, f"{nm}_grp", [nm], x=x, y=heli_y, z=z))

    # Objectives: id == displayed text, primary, no csv (ids must be unique: pad with trailing spaces).
    pts = marker_points or [(px + dx, pz + dz) for dx, dz in ((-1200, 800), (-300, 1300), (500, 1100), (1300, 600),
                                                              (1500, -500), (700, -1200), (-600, -900), (-1400, -300))]
    marker_actions: list[dict] = []
    for i, (x, z) in enumerate(pts, 1):
        ar, ob = f"marker_{i:02d}", text + " " * (i - 1)
        ok(S.wt_add_area(path, ar, "Point", x, ground_y, z))
        ok(S.wt_add_objective(path, ob, "", primary=True))
        marker_actions.append({"type": "moAddMissionObjective", "params": {"target": ob, "unit_or_area": ar}})
        marker_actions.append({"type": "moSetObjectiveStatus", "params": {"target": ob, "status": 1}})

    def resp(label: str, grp: str, team: str, tags: dict) -> dict:
        return {"type": "missionMarkAsRespawnPoint", "params": {"loc_name": label, "target": grp, "team": team,
                                                                "isIndividual": True, "showOnMap": True, "tags": tags}}

    air = {k: True for k in ("type_fighter", "type_assault", "type_bomber", "type_interceptor", "type_aa_fighter")}
    # Heli tags as in ExploreCargoPort; helis take the plane wing slots, so no extra player wings are needed.
    heli = {k: True for k in ("helicopter", "type_attack_helicopter", "type_utility_helicopter")}
    ok(S.wt_add_trigger(path, "onStartMission", events=[{"type": "initMission"}], actions=[
        {"type": "missionBattleArea", "params": {"area": "battle_area", "air": True, "ground": True,
                                                 "mapArea": False, "killOutOfBattleArea": False}},
        resp("PvP - Team A (tanks)", "pvp_A_tank_grp", "A", {"tank": True}),
        resp("PvP - Team B (tanks)", "pvp_B_tank_grp", "B", {"tank": True}),
        resp("PvP - Team A (air)", "pvp_A_air_grp", "A", air),
        resp("PvP - Team B (air)", "pvp_B_air_grp", "B", air),
        resp("Chill Outskirts - no weapons (tanks)", "chill_A_tank_grp", "A", {"tank": True}),
        resp("Chill Outskirts - no weapons (tanks)", "chill_B_tank_grp", "B", {"tank": True}),
        resp("Chill Outskirts - no weapons (air)", "chill_A_air_grp", "A", air),
        resp("Chill Outskirts - no weapons (air)", "chill_B_air_grp", "B", air),
        resp("PvP - Team A (heli)", "pvp_A_heli_grp", "A", heli),
        resp("PvP - Team B (heli)", "pvp_B_heli_grp", "B", heli),
        resp("Chill Outskirts - no weapons (heli)", "chill_A_heli_grp", "A", heli),
        resp("Chill Outskirts - no weapons (heli)", "chill_B_heli_grp", "B", heli),
    ] + marker_actions, actions_type="PERFORM_ALL"))

    def cond(math: str, check: str) -> list[dict]:
        return [{"type": "unitWhenInArea", "params": {"object": "PlayerSquad", "target": "chill_zone", "math": math,
                                                      "object_type": "isAlive", "check_objects": check}}]

    def setshoot(flag: bool) -> dict:
        return {"type": "unitSetProperties", "params": {"object": "PlayerSquad", "useForTriggerFiltered": True, "cannotShoot": flag}}

    def hint(msg: str) -> dict:
        return {"type": "playHint", "params": {"hintType": "bottom", "name": msg, "action": "show", "time": 6, "shouldFadeOut": True,
                                               "target": "PlayerSquad", "target_type": "isAlive", "useForTriggerFiltered": True}}

    ev = [{"type": "periodicEvent", "params": {"time": 0.3}}]
    # lock/unlock are idempotent so they can repeat; hints in a repeating trigger BLINK, so they live in a one-shot chain that re-arms.
    ok(S.wt_add_trigger(path, "chill_lock", enable_after_complete=True, events=ev, conditions=cond("2D", "any"), actions=[setshoot(True)]))
    ok(S.wt_add_trigger(path, "chill_unlock", enable_after_complete=True, events=ev, conditions=cond("notNear2D", "any"), actions=[setshoot(False)]))
    ok(S.wt_add_trigger(path, "chill_enter_hint", enabled=True, events=ev, conditions=cond("2D", "any"),
                        actions=[hint(f"CHILL ZONE: weapons disabled. Head towards the port to fight. | {text}"),
                                 {"type": "triggerEnable", "params": {"target": "chill_leave_hint"}}]))
    ok(S.wt_add_trigger(path, "chill_leave_hint", enabled=False, events=ev, conditions=cond("notNear2D", "all"),
                        actions=[hint(f"Leaving the chill zone: weapons enabled. | {text}"),
                                 {"type": "triggerEnable", "params": {"target": "chill_enter_hint"}}]))
    ok(S.wt_add_trigger(path, "infinite_ammo", enable_after_complete=True,
                        events=[{"type": "periodicEvent", "params": {"time": 0.5}}], conditions=cond("notNear2D", "any"),
                        actions=[{"type": "unitRestore", "params": {"target": "PlayerSquad", "useForTriggerFiltered": True,
                                                                    "ammoRestore": True, "ressurectIfDead": False, "fullRestore": False}}]))
    for k, v in (("locName", f"Thunder Aces | {text}"), ("locDesc", text), ("missionBriefing", text)):
        ok(S.wt_set_value(path, "mission_settings.mission", k, "t", v))
    log.append(str(S.wt_validate_mission(path)))
    return log
