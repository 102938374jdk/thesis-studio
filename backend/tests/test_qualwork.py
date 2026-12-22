"""質性彙整：一致性公式、飽和、出處編號、表格、匯出、舊專案升級與研究文件。"""
import io

import pytest
from docx import Document

A, B, C, D = "行政工作太多了。", "同事會互相幫忙。", "家長常常打電話來。", "我還是喜歡教書。"
TEXT = f"訪談者：最近如何？\n老師：{A}{B}\n老師：{C}{D}"


def add(client, P, participant="T01", text=TEXT, **attrs):
    t = client.post(f"{P}/transcripts", json={"title": participant, "participant": participant, "text": text, "deid_confirmed": True}).json()
    r = client.patch(f"{P}/transcripts/{t['id']}", json={"attributes": attrs})
    assert r.status_code == 200, r.text
    return t["id"]


def code(client, P, name, **kw):
    return client.post(f"{P}/codes", json={"name": name, **kw}).json()["id"]


def span(tid, s, text=TEXT):
    return {"transcript_id": tid, "start": text.index(s), "end": text.index(s) + len(s)}


def test_agreement_matches_hand_calculation(client, P):
    tid, x, y = add(client, P), code(client, P, "壓力"), code(client, P, "支持")
    for s, c in ((A, x), (C, x), (B, y)):
        client.post(f"{P}/codings", json={**span(tid, s), "code_id": c})
    for s, c in ((A, x), (B, y), (D, y)):
        assert client.post(f"{P}/second-codings", json={**span(tid, s), "code_id": c}).status_code == 200
    r = client.get(f"{P}/qual/agreement").json()
    # 4 句 × 2 編碼 = 8 個判斷；兩人各標 3 個、一致 2 個
    assert r["units"] == 4 and r["agree"] == pytest.approx(2 * 2 / 6)
    assert r["reliability"] == pytest.approx(2 * (2 / 3) / (1 + 2 / 3))
    po, pe = 6 / 8, (3 * 3 + 5 * 5) / 64
    assert r["kappa"] == pytest.approx((po - pe) / (1 - pe))
    assert {(d["quote"], d["only"]) for d in r["differences"]} == {(C, "first"), (D, "second")}
    # 第二位的標記不能混進主要統計
    assert {c["name"]: c["count"] for c in client.get(f"{P}/codes").json()} == {"壓力": 2, "支持": 1}
    assert len(client.get(f"{P}/transcripts/{tid}/second").json()) == 3
    # 合併編碼時一起搬走
    client.post(f"{P}/codes/{y}/merge", json={"into_id": x})
    assert {g["code_id"] for g in client.get(f"{P}/transcripts/{tid}/second").json()} == {x}


def test_saturation_orders_by_date_and_skips_uncoded(client, P):
    late, early = add(client, P, "T02", date="2026-11-20"), add(client, P, "T01", date="2026-10-01")
    add(client, P, "T03", date="2026-12-01")
    x, y = code(client, P, "壓力"), code(client, P, "支持")
    for tid, s, c in ((early, A, x), (early, B, y), (late, A, x)):
        client.post(f"{P}/codings", json={**span(tid, s), "code_id": c})
    r = client.get(f"{P}/qual/saturation").json()
    assert [(d["name"], d["new"], d["total"]) for d in r] == [("T01", 2, 2), ("T02", 0, 2)]
    assert "最後 1 份" in client.get(f"{P}/qual/tables/saturation").json()["text"]


def test_ref_search_bulk_and_cooccurrence(client, P):
    tid = add(client, P, kind="observation", date="2026-11-20")
    x, y = code(client, P, "壓力"), code(client, P, "家長")
    hits = client.get(f"{P}/qual/search", params={"q": "家長 行政"}).json()
    assert [h["quote"] for h in hits] == [A, C] and hits[1]["ref"] == "觀-T01-20261120-3"
    body = {"code_id": x, "items": [{k: h[k] for k in ("transcript_id", "start", "end")} for h in hits]}
    assert client.post(f"{P}/codings/bulk", json=body).json() == {"created": 2}
    assert client.post(f"{P}/codings/bulk", json=body).json() == {"created": 0}
    client.post(f"{P}/codings", json={**span(tid, "常常打電話"), "code_id": y})
    assert client.get(f"{P}/qual/cooccurrence").json() == [{"a": "壓力", "b": "家長", "n": 1}]
    assert client.get(f"{P}/quotes").json()[0]["ref"] == "觀-T01-20261120-2"
    assert client.get(f"{P}/qual/search").status_code == 400
    assert client.patch(f"{P}/transcripts/{tid}", json={"attributes": {"kind": "x"}}).status_code == 400


def test_tables_export_and_insert(client, P):
    assert client.get(f"{P}/qual/tables/themes").status_code == 400
    tid = add(client, P, date="2026-11-20", 年資="10 年*")
    root = code(client, P, "處境", level="selective", role="phenomenon", description="老師的處境")
    mid = code(client, P, "負荷", parent_id=root, level="axial", include="談到事情多")
    leaf = code(client, P, "行政", parent_id=mid)
    client.post(f"{P}/codings", json={**span(tid, A), "code_id": leaf})
    client.post(f"{P}/second-codings", json={**span(tid, A), "code_id": leaf})
    row = client.get(f"{P}/qual/tables/themes").json()["tables"][0]["rows"][0]
    assert (row["a"], row["b"], row["c"], row["n"], row["p"]) == ("處境", "負荷", "行政", "1", "1") and "訪-T01-20261120-2" in row["q"]
    assert client.get(f"{P}/qual/tables/participants").json()["tables"][0]["rows"][0]["x0"] == "10 年\\*"
    first = client.post(f"{P}/qual/tables", json={"kind": "themes"}).json()["analysis_id"]
    assert client.post(f"{P}/qual/tables", json={"kind": "themes"}).json()["analysis_id"] == first  # 重存是更新
    assert client.get(f"{P}/analyses/{first}").json()["title"] == "質性：主題、類別與編碼"
    client.post(f"{P}/memos", json={"title": "想法", "text": "先這樣"})
    for k in ("participants", "codebook", "themes", "sources", "paradigm", "saturation", "agreement", "transcripts", "memos"):
        r = client.get(f"{P}/qual/export/{k}")
        assert r.status_code == 200, (k, r.text)
        assert Document(io.BytesIO(r.content)).element.body is not None
    text = client.get(f"{P}/qual/export/coded").content.decode("utf-8-sig")
    assert "處境＞負荷＞行政" in text and A in text
    assert client.get(f"{P}/qual/export/x").status_code == 400


def test_code_rules_memos_and_overview(client, P):
    c = client.post(f"{P}/codes", json={"name": "壓力", "include": "要標", "role": "causal"}).json()
    assert (c["include"], c["exclude"], c["role"], c["count"]) == ("要標", "", "causal", 0)
    assert client.patch(f"{P}/codes/{c['id']}", json={"include": "", "exclude": "不標"}).json()["exclude"] == "不標"
    assert client.get(f"{P}/codes").json()[0]["include"] == ""
    assert client.post(f"{P}/codes", json={"name": "x", "role": "bad"}).status_code == 400
    m = client.post(f"{P}/memos", json={"title": "討論", "kind": "peer", "code_id": c["id"]}).json()["id"]
    assert client.put(f"{P}/memos/{m}", json={"title": "改", "kind": "peer"}).status_code == 200
    assert client.get(f"{P}/memos").json()[0]["title"] == "改"
    o = client.get(f"{P}/qual/overview").json()
    assert len(o["steps"]) == 6 and {x["term"]: x["done"] for x in o["checks"]}["同儕檢核"] is True
    assert client.delete(f"{P}/memos/{m}").status_code == 200 and client.delete(f"{P}/memos/{m}").status_code == 404


def test_word_transcript_is_read_but_not_stored(client, P):
    doc, buf = Document(), io.BytesIO()
    doc.add_paragraph("訪談者：你好")
    t = doc.add_table(1, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "老師", "還好"
    doc.save(buf)
    r = client.post(f"{P}/transcripts/read-file", files={"file": ("a.docx", buf.getvalue())})
    assert r.json()["text"] == "訪談者：你好\n老師　還好" and client.get(f"{P}/transcripts").json() == []
    assert client.post(f"{P}/transcripts/read-file", files={"file": ("a.docx", b"bad")}).status_code == 400


def test_old_project_gets_new_tables_without_looking_modified(client, P):
    from app import db
    from app.core import projects
    from app.web import _digest

    root = projects.project_dir(P.rsplit("/", 1)[-1])
    before = _digest(root)
    con = db.connect(root / "project.sqlite")
    for t in db.ADDED:
        con.execute(f"DROP TABLE {t}")
    con.commit()
    con.close()
    assert client.get(f"{P}/codes").json() == [] and client.get(f"{P}/memos").json() == []
    assert _digest(root) == before
    client.post(f"{P}/memos", json={"title": "a"})
    assert _digest(root) != before


def test_research_docs(client, P):
    base = f"{P}/research-docs"
    assert client.put(f"{base}/info", json={"topic": "測試題目", "nope": "x"}).status_code == 200
    d = client.get(base).json()
    assert {f["key"]: f["value"] for f in d["fields"]}["topic"] == "測試題目"
    for k in d["docs"]:
        r = client.get(f"{base}/{k['kind']}")
        assert r.status_code == 200, k
        doc = Document(io.BytesIO(r.content))
        text = "\n".join(p.text for p in doc.paragraphs)
        assert k["title"] in text and "None" not in text
        if k["kind"].startswith(("consent", "letter")):
            assert "測試題目" in text and "＿" in text
    assert client.get(f"{base}/x").status_code == 404
