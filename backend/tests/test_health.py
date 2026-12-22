from helpers import add_block, section_id
from test_gaps import add_source


def test_blank_scores_zero(client, P):
    r = client.get(f"{P}/health").json()
    assert r["score"] == 0 and r["ai_tone"]["total"] == 0 and len(r["chapters"]) == 5
    assert all(p["detail"] for p in r["score_parts"])
    assert sum(p["max"] for p in r["score_parts"]) == 100


def test_detects_tone_coverage_long_sentences(client, P):
    a = add_source(P, "甲研究", "王")
    sid = section_id(P, 1, "研究背景與動機")
    b1 = add_block(P, sid, "值得注意的是，教學質量扮演著重要的角色，不僅影響學生，更影響教師。")
    add_block(P, sid, "長" * 100 + f"[@S{a}]。")
    r = client.get(f"{P}/health").json()
    phrases = {h["phrase"]: h for h in r["ai_tone"]["hits"]}
    assert {"值得注意的是", "扮演著…的角色", "質量"} <= set(phrases)
    assert "不僅…更…" not in phrases  # 單次在容許值內
    assert phrases["質量"]["category"] == "大陸用語" and "品質" in phrases["質量"]["suggestion"]
    assert phrases["質量"]["places"][0]["block_id"] == b1
    ch1 = r["chapters"][0]
    assert ch1["paragraphs"] == 2 and ch1["cited_paragraphs"] == 1 and ch1["citation_coverage"] == 0.5
    assert [x["length"] for x in r["long_sentences"]] == [101]
    assert r["totals"]["sources_used"] == 1 and 0 < r["score"] < 40
