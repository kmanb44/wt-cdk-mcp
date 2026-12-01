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

## Editor tips (for answering user questions)
Space = free camera (WASD, Shift = fast); Q/W/E/R select/move/rotate/scale; P properties; H select by name; Z focus selection; Ctrl+M save; Ctrl+Alt+D drop to ground; F11 plugin list (disable `(filter) HeightMap` to hide the heightmap); Environment tab → "Sun #1 color multiplier" for brightness; console button shows errors in red.
