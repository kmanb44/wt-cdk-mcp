---
name: war-thunder-cdk
description: Create and edit War Thunder CDK mission files (.blk) — units, zones/waypoints, triggers, objectives — and answer questions about the Mission Editor. Use when the user mentions War Thunder missions, the CDK, mission editor, .blk missions, triggers, or UserMissions.
---

# War Thunder CDK missions

Backed by the `war-thunder-cdk` MCP server (tools prefixed `wt_`). Prefer the tools over hand-editing text:
they validate against the editor's own scheme files, so invalid events/actions/parameters are rejected.

## Layout (default Steam install)
- Game: `C:\Program Files (x86)\Steam\steamapps\common\War Thunder` (override with env `WT_DIR`)
- Missions: `<game>\UserMissions\*.blk` (+ `<mission>.csv` for objective text). Samples: `sample01_bulge_simple.blk` … are the best reference.
- CDK: `<game>\WarThunderCDK`. Launch the mission editor with `missioned.cmd`, the full editor with `dagored.cmd`.
- Valid element names live in `<CDK>\dagor_cdk\windows-x86_64\plugins\daEditorX\missions\{actions,conditions,events,misObjs,units,waypoints}\*.scheme.nut` — `wt_list_catalog` / `wt_get_scheme` read them.

## A mission = location + mission
`mission_settings.mission.level` picks the map (`levels/bulge.bin`; `wt_list_levels`). `mission.name` must be globally unique.
Top-level blocks of a mission file: `mission_settings, imports, triggers, mission_objectives, variables, dialogs, airfields, effects, units, areas`.

## Workflow
1. `wt_new_mission` (name, level, campaign, environment, weather).
2. `wt_add_unit` — the player unit with `set_as_player=true` (otherwise the editor errors `[MissionSettings] Target [unit] '' not found!` on save). Army 1 = player/allies, 2 = enemies. `numInWing` in props splits a squad into pairs.
3. `wt_add_area` for waypoints/zones (Point, Sphere, Cylinder, Box). Coordinates are metres from the location origin; y is height above sea level (keep waypoints above terrain).
4. `wt_add_trigger`. The whole mission logic is triggers = events + conditions + actions.
   - Event `initMission` fires once at start; `periodicEvent{time}` re-checks every N seconds (default for conditional triggers).
   - Chain triggers: start disabled (`enabled=false`) and enable with the `triggerEnable` action from the previous trigger.
   - Typical route mission: `mission_start` (initMission → missionMarkAsWaypoint visible+primary) → `to_waypoint02` (condition `playersDistanceBetween` target=waypoint01, value=500, math=2D → hide point, show next, `triggerEnable`) → `to_the_end` (disabled; `moSetObjectiveStatus` status=2, `wait` 3s, `missionCompleted`).
5. Objectives: `wt_add_objective` (also writes the quest text to `<mission>.csv`, UTF-8, `"id";"English text"`), then finish it from a trigger with `moSetObjectiveStatus` (status 2 = completed).
6. **Always** run `wt_validate_mission` after edits and fix errors; warnings about targets not found mean a typo'd unit/area/trigger name.
7. Tell the user to open the mission in the Mission Editor (run `missioned.cmd`) or run it from the game to confirm — the tools cannot launch the game.

## Rules and gotchas
- Never invent event/condition/action names or parameters — look them up with `wt_list_catalog`/`wt_get_scheme`. Params with a `def` are auto-filled; enum params must match `options` exactly (case-sensitive).
- Target-typed params (`target`, `object`, …) take the *name* of a unit, area, trigger or objective.
- Writes keep a `<file>.bak`. Comments in the original file are lost on rewrite; formatting is normalised.
- Sphere/Cylinder/Box zone scale encoding is the editor's convention but unverified outside the editor — ask the user to eyeball sizes once.
- Object groups from existing in-game rendInst objects: create `WarThunder\content\pkg_local\gameData\objectGroups\<name>.blk` with `className:t="composit"` and a `node{ type:t="rendInst" name:t="#<rendinst_name>" tm:m=[[1,0,0][0,1,0][0,0,1][0,0,0]] placeOnCollision:b=yes }`. Use `wt_set_value`/`wt_add_block` or write the file directly.
- BLK syntax: `name:type=value`, blocks `name{ ... }`, types `t` text, `i` int, `r` real, `b` bool (`yes`/`no`), `p2/p3` vectors, `m` 4x3 matrix (3 rotation rows + position row).

## Fastest path: `wt_build_custom_battle`
One call builds the whole proven 24/7 mission (PvP tank/air/heli spawns per team, far "chill" no-weapons spawn zone (also with tank/air/heli spawns) with enter/leave hints, infinite ammo outside it,
16+16 player wings per team + `PlayerSquad`, 8 decorative always-visible objectives named after `text`, multiplayer settings, no battle area). Parameters:
`text` (e.g. `discord.gg/xyz`), `pvp_x/pvp_z`, `chill_x/chill_z`, `chill_radius`. Then tweak with the other tools. Source: `wt_cdk_mcp/recipes.py` (read it for the exact
trigger layout). Known-good values on `levels/avg_container_port.bin`: port/PvP spawns around (0,0) (port is ~origin), chill spawn mirrored to the map corner
(-15000, 15000) or (15000, -15000), `chill_radius` default 20000 (a matter of taste; 25333 reached ~2/3 of the way to the port, the user later shrank it to 21533).
**Free roam on tank maps** (verified live): `avg_*` tank maps have a tank border built into the level that destroys tanks outside it, and no mission
setting removes it (`killOutOfBattleArea=false` and removing `missionBattleArea` did not help). What works: `unitSetProperties isImmortal=true` on the
vehicle - the recipe sets it with `cannotShoot` in the chill zone (and clears both on leaving), so tanks survive anywhere inside the chill zone.
Air maps (`air_*`) have no tank border at all. The recipe declares no `missionBattleArea` (the tested setup).
Each team needs its OWN chill spawn zones/squad (sharing one squad left team A without a spawn). Infinite ammo = `unitRestore ammoRestore=true` on
`PlayerSquad` (filtered) every 0.5s. Hints inside a repeating trigger blink: use a one-shot chain that re-arms itself.
Heli spawns: air Sphere (~200 m up) → squad → respawn point with tags `helicopter`, `type_attack_helicopter`, `type_utility_helicopter` (from
ExploreCargoPort). Helis use the plane wing slots from `wt_add_player_wings`; no separate heli wings are needed.
The "E5"/"F6" grid tags next to objectives are added by the game from their map position - they cannot be removed.
No reference files are needed: everything learned from ExploreCargoPort / nht / PVP_TankPolygon is encoded in the tools and this file.

## Recipe: 24/7 custom-battle (PvP) mission with several spawns
Reference: `PVP_TankPolygon_v1.blk` (read it with `wt_read_block`; units can now be read by name, e.g. `units.teamA_tanks_spawn_grp`).
1. `wt_new_mission` on the level (e.g. `levels/avg_container_port.bin`), then `wt_configure_multiplayer` (endless time/score, ranks, allowed unit types).
2. One dummy player unit with `set_as_player=true` (still required), army 1.
3. Spawns: `wt_add_area` Spheres (tanks need open ground; keep y just above terrain) → `wt_add_squad` (area_squad) per spawn → in an `initMission` trigger one
   `missionMarkAsRespawnPoint` per spawn: `target`=squad, `team`=A/B/Both, `loc_name`=label shown on the spawn screen, `isIndividual`=true, `tags`={tank:true}
   (set only the vehicle classes that may use it; tag defaults differ: tank/ship are false by default, air is true).
   `missionBattleArea` (a Box area) is optional; the recipe leaves it out (see "Free roam on tank maps").
   **Players**: call `wt_add_player_wings` (16 tank + 16 plane wings per team + a `PlayerSquad` of all of them) instead of one dummy unit. Real server
   missions do this; each spawned player takes a wing slot of their vehicle type.
4. A "no weapons" (chill) zone, the way ExploreCargoPort does it (a real working server mission): a trigger with `periodicEvent` 0.3s, `enable_after_complete=true`,
   condition `unitWhenInArea` (object=`PlayerSquad`, target=zone) and action `unitSetProperties` (object=`PlayerSquad`, `useForTriggerFiltered=true`,
   `cannotShoot=true`; also `isImmortal`, `speed`, `engineFire`, `forceVisibleOnMap`, `plane:{thrust_mult}` exist). Re-enable with another trigger on an area
   (or `math=notNear2D`) setting `cannotShoot=false`. Set `isImmortal` the same way (true inside, false outside) so tanks in an off-map chill zone
   are not destroyed by the map border. For per-player enter/leave messages use a unit var: `unitSetVar` (object_var_name) and filter the condition
   with `object_var_name/object_var_comp_op/object_var_value`; show text with `playHint` (hintType `bottom`, literal text in `name`, target=`PlayerSquad`,
   `useForTriggerFiltered=true`). `playerControls` / `unitSetZeroAmmo` did NOT work for this in a live battle - do not use them.
5. Decorative "objectives" with no goal: `wt_add_objective` with **objective_id = the exact text to show** (ExploreCargoPort does this: ids such as
   "Just Explore and have fun! "; duplicates differ by trailing spaces), `primary=true`, no csv. At `initMission` do `moSetObjectiveStatus` status=1 (the sample
   does this) and, for a map icon, `moAddMissionObjective` (unit_or_area=area). Never complete them. The earlier approach (secondary objectives + csv keys +
   moAddMissionObjective only) showed a blank list in live battles.

### Lessons from in-game testing (keep these true)
- Localisation lives in `usr_<missionfile>.csv` with header `<ID|readonly|noverify>;<English>;<Russian>;<Comments>` (a plain `<mission>.csv` is ignored:
  objectives then show blank in custom battles and as raw ids in solo). `wt_add_objective` now writes this file and the `missions/<name>` title keys.
- `missionMarkAsRespawnPoint` with `team=Both` is used by ExploreCargoPort (works there, with `isStrictSpawn=yes`, `canSpawnOnNeutral=yes`, full `tags` block,
  `loc_name` as plain text, `target` = several areas or a squad), but my own Both point gave "No respawn base to start" once (cause unknown, maybe off-map).
  One point per team (A and B) is proven; the tool writes the editor's explicit flags (spawnEffect, isStrictSpawn, ... offset).
- ExploreCargoPort facts: full level extent in objects is x -19800..24600, z -13400..20900; the port is roughly within +-2000 of the origin. It sets
  `deathPenaltyMul=0`, `respawnTimeMultiplier=0.1`, `restoreType=attempts`, `gt_mp_capture=yes`, `scoreLimit=29000`, all `missionType` flags no.
  `unitSetProperties` `set` groups (Unit status / Attack params ...) are stored FLAT; `wt_add_trigger` now writes them flat and accepts child names directly.
  Other tricks seen: `plane.thrust_mult` boost zones, `isImmortal`+`cannotShoot` "immortal" areas, `unitPutToSleep/unitWakeUp`, `addTextToUnit` labels.
- Zones must be on valid ground INSIDE the map. The tools cannot read terrain or map bounds, so ask the user for real coordinates (editor cursor / Ctrl+Alt+D)
  instead of guessing; a spawn zone off-map or in water also gives "No respawn base to start".

- Triggers run ONCE and then disable themselves unless `enable_after_complete=true`; "while in zone" logic needs that flag or two triggers that enable each other.
- Tickets: the game reads `scoreLimit` from the nested `mission_settings.mission.mission` block too (`wt_configure_multiplayer` writes both).
- Team mapping follows the sample: `player` = team A = army 2, `player_teamB` = team B = army 1, and BOTH need a `wing` (dummy unit) or that team misbehaves.
- Scheme `set` controls (e.g. unitSetZeroAmmo "Planes units") are optional groups: never write them as values. Names with spaces/slashes are quoted on save.
- Weapon lock: use `unitSetProperties cannotShoot` on `PlayerSquad` (see recipe step 4). `playerControls` did not stop fire live; `unitSetZeroAmmo` is unverified.
- Objective text: use the display text itself as the objective id, primary, no csv (see recipe step 5).

## Editor tips (for answering user questions)
Space = free camera (WASD, Shift = fast); Q/W/E/R select/move/rotate/scale; P properties; H select by name; Z focus selection; Ctrl+M save; Ctrl+Alt+D drop to ground; F11 plugin list (disable `(filter) HeightMap` to hide the heightmap); Environment tab → "Sun #1 color multiplier" for brightness; console button shows errors in red.
