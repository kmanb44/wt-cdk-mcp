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


def test_new_mission_needs_player():
    tree = missions.new_mission("t", "levels/bulge.bin")
    res = missions.validate(tree)
    assert not res["ok"] and any("wing" in e for e in res["errors"])
