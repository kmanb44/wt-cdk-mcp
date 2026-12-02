# wt-cdk-mcp

An [MCP](https://modelcontextprotocol.io) server and [Claude](https://claude.com/claude-code) skill for creating, editing and validating **War Thunder CDK mission files** (`.blk`).

Ask Claude for "a Bulge mission where I fly a P-39 through three waypoints, then kill four fighters" and it builds a valid mission file, checking every trigger against the real Mission Editor definitions.

> **Unofficial.** Not affiliated with or endorsed by Gaijin Entertainment. War Thunder is a trademark of Gaijin Entertainment. This repo contains **no game files**; it reads the CDK you have installed.

## Requirements
- War Thunder + the **WarThunderCDK** installed inside the game folder (default `C:\Program Files (x86)\Steam\steamapps\common\War Thunder`)
- Python 3.10+

## Quick install (let your agent do it)
Paste this into your coding agent (Claude Code etc.):

> Install the War Thunder CDK MCP server and skill from https://github.com/kmanb44/wt-cdk-mcp: clone the repo, run `pip install -e .` in it, register the MCP server `war-thunder-cdk` (command `python`, args `-m wt_cdk_mcp.server`, env `WT_DIR` = my War Thunder install folder) in my MCP config, and copy `.claude/skills/war-thunder-cdk` into my skills folder. Then tell me to restart the client and check that the `wt_*` tools appear.

## Setup
```powershell
pip install -e .
```
Open this folder in Claude Code; `.mcp.json` registers the server automatically. If your game is elsewhere, set `WT_DIR`:
```powershell
$env:WT_DIR = "C:\Program Files (x86)\Steam\steamapps\common\War Thunder"
```
To use it from another project or Claude Desktop, add to your MCP config:
```json
{ "mcpServers": { "war-thunder-cdk": { "command": "python", "args": ["-m", "wt_cdk_mcp.server"], "env": { "WT_DIR": "C:\\path\\to\\War Thunder" } } } }
```
and copy `.claude/skills/war-thunder-cdk` into your skills folder.

## Tools
| Tool | Purpose |
|---|---|
| `wt_list_catalog`, `wt_get_scheme` | Valid actions / conditions / events / units and their parameters |
| `wt_list_missions`, `wt_list_levels` | Find missions and maps |
| `wt_summarize_mission`, `wt_read_block` | Read a mission |
| `wt_new_mission`, `wt_add_unit`, `wt_add_area`, `wt_add_trigger`, `wt_add_objective` | Build a mission |
| `wt_add_squad`, `wt_add_player_wings`, `wt_configure_multiplayer` | Spawn groups, player slots, PvP settings |
| `wt_build_custom_battle` | One-call 24/7 PvP mission with a no-weapons chill zone, infinite ammo and objectives |
| `wt_set_value`, `wt_add_block`, `wt_remove` | Generic edits |
| `wt_validate_mission` | Check settings, player, trigger types/params/enums, target names |

## How it works
- `blk.py` parses/serializes Dagor BLK text (round-trips 99.6% of the .blk files shipped with the CDK; the rest are terrain assets).
- `schemes.py` reads the editor's `*.scheme.nut` definitions so element names and parameters are never guessed.
- `missions.py` builds and validates mission structures; `server.py` exposes them as MCP tools.

## Caveats
- Writes create a `.bak` copy first; comments in the original file are not preserved and formatting is normalised.
- Zone scale encoding (sphere/cylinder/box) is unverified outside the editor.
- The tools can't launch the game; open results in the Mission Editor (`missioned.cmd`) to confirm.

## Development
```powershell
pip install -e ".[dev]"
pytest
```

## License
MIT
