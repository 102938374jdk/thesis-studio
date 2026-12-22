import io

import pytest

SPEC = {"points": 5, "labels": ["非常不同意", "不同意", "普通", "同意", "非常同意"],
        "dimensions": [{"name": "自我效能", "definition": "指教師對自己能有效教學、班級經營與促進學生學習的信念程度"}]}


def _make(client, P, **extra):
    return client.post(f"{P}/instruments", json={"name": "自我效能量表", "kind": "scale", "spec": SPEC, **extra}).json()


def test_generate_is_draft_from_definition(client, P):
    iid = _make(client, P)["id"]
    r = client.post(f"{P}/instruments/{iid}/generate", json={"per_dimension": 5, "reversed_per_dimension": 1}).json()
    items = r["items"]
    assert len(items) == 5 and sum(i["reversed"] for i in items) == 1
    assert len({i["text"] for i in items}) == 5
    assert all(any(f in i["text"] for f in ("有效教學", "班級經營", "促進學生學習")) for i in items)
    assert client.get(f"{P}/instruments/{iid}").json()["items"] == []
    assert client.post(f"{P}/instruments/{iid}/generate",
                       json={"per_dimension": 2, "reversed_per_dimension": 3}).status_code == 400


def test_interview_outline(client, P):
    i = client.post(f"{P}/instruments", json={"name": "訪談", "kind": "interview", "spec": {
        "topic": "工作壓力", "population": "國中教師", "questions": ["教師如何因應工作壓力？"]}}).json()
    items = client.post(f"{P}/instruments/{i['id']}/generate", json={}).json()["items"]
    assert [x["dimension"] for x in items][0] == "開場" and items[-1]["dimension"] == "結尾"
    assert any("因應工作壓力" in x["text"] and x["probes"] for x in items if x["dimension"] == "核心")


def test_cvi_hand_calculation(client, P):
    inst = _make(client, P, items=[{"dimension": "自我效能", "text": f"題{n}"} for n in (1, 2, 3)])
    iid, ids = inst["id"], [i["id"] for i in inst["items"]]

    def rate(expert, scores):
        return client.post(f"{P}/instruments/{iid}/cvi/ratings", json={
            "expert": expert, "ratings": [{"item_id": i, "score": s} for i, s in zip(ids, scores)]})

    assert rate("E1", [5, 4, 4]).status_code == 400
    rate("E1", [4, 4, 1])
    two = rate("E2", [3, 2, 2]).json()
    assert two["n_experts"] == 2 and "少於" not in two["note"] and "不穩定" in two["note"]
    rate("E3", [4, 4, 2])
    rate("E4", [4, 3, 3])
    r = client.get(f"{P}/instruments/{iid}/cvi").json()
    # 題1 4/4；題2 3/4；題3 1/4
    assert [x["i_cvi"] for x in r["items"]] == [1.0, 0.75, 0.25]
    assert r["s_cvi_ave"] == pytest.approx(2 / 3) and r["s_cvi_ua"] == pytest.approx(1 / 3)
    pc = 4 * 0.5 ** 4
    assert r["items"][1]["kappa"] == pytest.approx((0.75 - pc) / (1 - pc))
    assert [x["decision"] for x in r["items"]] == ["保留", "修改", "刪除"]
    assert r["threshold"] == 1.0
    assert client.delete(f"{P}/instruments/{iid}/cvi/experts/E4").status_code == 200
    assert client.get(f"{P}/instruments/{iid}/cvi").json()["n_experts"] == 3


def test_reorder_and_export_docx(client, P):
    from docx import Document
    from docx.oxml.ns import qn

    inst = _make(client, P, items=[{"dimension": "自我效能", "text": "甲題"},
                                   {"dimension": "自我效能", "text": "乙題", "reversed": True}])
    iid, ids = inst["id"], [i["id"] for i in inst["items"]]
    assert client.post(f"{P}/instruments/{iid}/reorder", json={"ids": ids[:1]}).status_code == 400
    client.post(f"{P}/instruments/{iid}/reorder", json={"ids": ids[::-1]})
    for kind, col in (("survey", 1), ("cvi_form", 2)):
        r = client.get(f"{P}/instruments/{iid}/export?kind={kind}")
        assert "filename*=UTF-8''%E8%87%AA" in r.headers["content-disposition"]
        doc = Document(io.BytesIO(r.content))
        assert doc.styles["Normal"].element.rPr.rFonts.get(qn("w:eastAsia")) == "標楷體"
        assert doc.styles["Normal"].font.name == "Times New Roman"
        first = doc.tables[0].rows[1].cells[col].text
        assert first == ("乙題" if kind == "survey" else "乙題（反向題）")
    assert client.get(f"{P}/instruments/{iid}/export?kind=xxx").status_code == 400
