from wt_cdk_mcp import blk, missions


SAMPLE = '''
a:t="x"
include "other.blk"
"quoted name":i=1
blk{
  v:r=1.5
  m:m=[[1, 0, 0] [0, 1, 0] [0, 0, 1] [1, 2, 3]]
  p:p2=1, 2
  sub{ b:b=yes }
}
'''


def test_roundtrip():
    tree = blk.parse(SAMPLE)
    assert blk.parse(blk.serialize(tree)) == tree


def test_values():
    tree = blk.parse(SAMPLE)
    inner = blk.find_block(tree, "blk")
    assert blk.get(inner, "v") == 1.5
    assert blk.get(inner, "m")[3] == [1.0, 2.0, 3.0]
    assert blk.get(blk.find_block(tree, "blk.sub"), "b") is True


def test_squad_roundtrip_and_name_lookup():
    tree = missions.new_mission("t", "levels/bulge.bin")
    units = missions._section(tree, "units", create=True)
    units.append(("b", "area_squad", missions.make_squad("grp", ["a", "b"], 1, 2, 3)))
    tree = blk.parse(blk.serialize(tree))
    sq = blk.find_block(tree, "units.grp")
    assert sq is not None
    assert [blk.to_py(e[2], e[3]) for e in blk.find_block(sq, "props") if e[1] == "squad_members"] == ["a", "b"]


def test_configure_multiplayer():
    tree = missions.new_mission("t", "levels/bulge.bin")
    missions.configure_multiplayer(tree, tanks=True, ships=False)
    m = blk.find_block(tree, "mission_settings.mission")
    assert blk.get(m, "gt_mp_solo") is True and blk.get(m, "timeLimit") == 100000
    assert blk.get(blk.find_block(m, "allowedUnitTypes"), "isShipsAllowed") is False


def test_hints_parse():
    from wt_cdk_mcp import schemes
    text = 'let s={controls=[{name="control", type="text"} /*options=[\n"ALL",\n//x\n"ID_FIRE_GM"\n]*/ ]}'
    assert schemes.parse_hints(text) == {"control": ["ALL", "ID_FIRE_GM"]}


def test_quoted_names_roundtrip():
    tree = [("b", "a b/c.d ", [("v", "x y", "i", "1")])]
    assert blk.parse(blk.serialize(tree)) == tree


def test_set_controls_not_emitted():
    _, body = missions.build_element("actions", "unitSetZeroAmmo", {"target": "u"})
    assert not any(" " in e[1] for e in body)


def test_new_mission_needs_player():
    tree = missions.new_mission("t", "levels/bulge.bin")
    res = missions.validate(tree)
    assert not res["ok"] and any("wing" in e for e in res["errors"])


def test_set_children_written_flat():
    name, body = missions.build_element("actions", "unitSetProperties", {"object": "x", "cannotShoot": True, "isImmortal": False})
    names = [e[1] for e in body]
    assert "cannotShoot" in names and "isImmortal" in names
    assert not any(e[0] == "b" and e[1] == "Attack params" for e in body)
    tree = [("b", "triggers", [("b", "t", missions.make_trigger("t", None, None, [{"type": "unitSetProperties", "params": {"object": "x", "cannotShoot": True}}]))])]
    assert missions.validate(tree)["warnings"] == [] or all("cannotShoot" not in w for w in missions.validate(tree)["warnings"])


def test_player_wings():
    tree = missions.new_mission("t", "levels/avg_container_port.bin")
    names = missions.add_player_wings(tree, 2)
    assert names == ["atank_01", "atank_02", "aplane_01", "aplane_02", "btank_01", "btank_02", "bplane_01", "bplane_02"]
    ms = blk.find_block(tree, "mission_settings")
    assert [e[3] for e in blk.find_block(ms, "player_teamB") if e[1] == "wing"].__len__() == 4
    squad = [e for e in blk.find_block(tree, "units") if e[1] == "squad"][0]
    assert len([e for e in blk.find_block(squad[2], "props") if e[1] == "squad_members"]) == 8


def test_recipe_builds_valid_mission(tmp_path):
    from wt_cdk_mcp import server
    out = server.wt_build_custom_battle(str(tmp_path / "m.blk"), "t_recipe", "levels/avg_container_port.bin", "example.gg/x")
    assert "'ok': True" in out
    text = (tmp_path / "m.blk").read_text(encoding="utf-8")
    for grp in ("pvp_A_heli_grp", "pvp_B_heli_grp", "chill_A_heli_grp", "chill_B_heli_grp"):
        assert f'name:t="{grp}"' in text and f'target:t="{grp}"' in text
    assert text.count("type_attack_helicopter:b=yes") == 4
    # chill zone: immortal (survives the tank-map border) and no battle area
    assert "isImmortal:b=yes" in text and "isImmortal:b=no" in text
    assert "missionBattleArea" not in text
