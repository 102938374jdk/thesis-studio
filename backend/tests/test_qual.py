from pathlib import Path

from app.services import deidentify

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "interview.txt"


def test_deidentify_offsets_types_and_merge():
    text = ("我叫陳小華，在新北市板橋區文化路一段188號的忠孝國中任教，手機0912-345-678，"
            "信箱 a.b@mail.edu.tw，身分證A123456789。王大明主任很照顧我，王大明上週找我。")
    r = deidentify.preview(text, [{"term": "忠孝", "replacement": "甲"}])
    hits = r["hits"]
    assert all(text[h["start"]:h["end"]] == h["text"] for h in hits)
    assert all(a["end"] <= b["start"] for a, b in zip(hits, hits[1:]))  # 不重疊
    types = {h["type"] for h in hits}
    assert {"姓名", "地址", "手機", "電子郵件", "身分證", "自訂"} <= types
    for secret in ("陳小華", "王大明", "忠孝", "188號", "0912", "@", "A123456789"):
        assert secret not in r["masked"]
    school = next(h for h in hits if "忠孝" in h["text"])
    assert school["text"] == "忠孝國中" and school["replacement"] == "甲"  # 重疊命中合併
    wang = {h["replacement"] for h in hits if h["text"] == "王大明"}
    assert len(wang) == 1 and sum(h["text"] == "王大明" for h in hits) == 2
    assert "逐字" in r["notice"]


def test_deidentify_avoids_common_words():
    text = ("我很高興，方法很多。林務單位、許多老師、高中老師、對方老師、連老師都不懂，"
            "我們國中的科任老師很忙，考上大學後在小學老師身邊實習。")
    assert deidentify.preview(text)["hits"] == []


def test_transcript_requires_confirmation_and_coding_bounds(client, P):
    assert client.post(f"{P}/transcripts", json={"title": "a", "text": "內容"}).status_code == 400
    text = SAMPLE.read_text("utf-8")
    t = client.post(f"{P}/transcripts", json={"title": "T01", "participant": "T01", "text": text,
                                              "deid_confirmed": True}).json()
    assert "text" not in client.get(f"{P}/transcripts").json()[0]
    a = client.post(f"{P}/codes", json={"name": "壓力"}).json()
    b = client.post(f"{P}/codes", json={"name": "行政負荷", "parent_id": a["id"]}).json()
    c = client.post(f"{P}/codes", json={"name": "表單", "parent_id": b["id"]}).json()
    # 循環 parent
    assert client.patch(f"{P}/codes/{a['id']}", json={"parent_id": c["id"]}).status_code == 400
    assert client.patch(f"{P}/codes/{a['id']}", json={"parent_id": a["id"]}).status_code == 400
    start = text.index("行政表單很多")
    base = {"transcript_id": t["id"], "code_id": c["id"]}
    for s, e in ((-1, 5), (5, 5), (0, len(text) + 1)):
        assert client.post(f"{P}/codings", json={**base, "start": s, "end": e}).status_code == 400
    g = client.post(f"{P}/codings", json={**base, "start": start, "end": start + 6}).json()
    assert g["quote"] == "行政表單很多"
    assert [q["quote"] for q in client.get(f"{P}/quotes?code_id={a['id']}").json()] == ["行政表單很多"]
    assert client.get(f"{P}/quotes?code_id={a['id']}&include_children=false").json() == []
    matrix = client.get(f"{P}/code-matrix").json()
    assert matrix["matrix"] == [[0], [0], [1]]
    # 併入祖先
    assert client.post(f"{P}/codes/{c['id']}/merge", json={"into_id": a["id"]}).status_code == 200
    counts = {x["id"]: x["count"] for x in client.get(f"{P}/codes").json()}
    assert counts == {a["id"]: 1, b["id"]: 0}
    detail = client.get(f"{P}/transcripts/{t['id']}").json()
    assert detail["codings"][0]["code_name"] == "壓力"


def test_offline_suggestions_are_verbatim_and_skip_interviewer(client, P):
    text = SAMPLE.read_text("utf-8")
    t = client.post(f"{P}/transcripts", json={"title": "T01", "text": text, "deid_confirmed": True}).json()
    r = client.post(f"{P}/transcripts/{t['id']}/suggest-codes").json()
    assert r["provider"] == "offline" and r["suggestions"]
    for s in r["suggestions"]:
        assert text[s["start"]:s["end"]] == s["quote"]
        line = text[:s["start"]].rsplit("\n", 1)[-1]
        assert not line.startswith("訪談者")


def test_ai_suggestions_drop_fabricated_quotes():
    from app.services import coding

    class Fake:
        def generate(self, *a, **k):
            return '[{"name":"真","quote":"壓力很大","reason":""},{"name":"假","quote":"我想離職","reason":""}]'

    out = coding.ai_suggestions(Fake(), "T01：最近壓力很大。", [])
    assert [x["name"] for x in out] == ["真"] and out[0]["start"] == "T01：最近壓力很大。".index("壓力很大")
