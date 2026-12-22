from helpers import add_block, section_id
from test_gaps import add_source


def test_orphan_overused_uncited(client, P):
    a = add_source(P, "甲研究", "王")
    b = add_source(P, "乙研究", "李")
    theory = section_id(P, 2, "理論基礎")
    add_block(P, theory, f"研究指出如此[@S{a}]。" * 5)
    orphan = section_id(P, 1, "研究背景與動機")
    add_block(P, orphan, "有內容但沒有引用。")
    add_block(P, section_id(P, 1, "研究目的"), "本研究目的如下。")
    add_block(P, section_id(P, 4, "量化分析結果"), "結果如下。")
    r = client.get(f"{P}/graph").json()
    nodes = {n["id"]: n for n in r["nodes"]}
    assert nodes[f"c{orphan}"]["flags"] == ["orphan"]
    assert [i["node_ids"] for i in r["issues"] if i["type"] == "orphan"] == [[f"c{orphan}"]]
    assert nodes[f"s{a}"]["flags"] == ["overused"] and nodes[f"s{a}"]["cite_count"] == 5
    assert nodes[f"s{b}"]["flags"] == ["uncited"]
    assert {"source": f"c{theory}", "target": f"s{a}", "type": "cites", "weight": 5} in r["links"]
    assert "v自我效能" in nodes and any(x["type"] == "studies" for x in r["links"])
