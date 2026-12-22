"""模組 1、2、4、防幻覺、版本與專案生命週期。"""
import io
import zipfile

import pytest
from docx import Document

from app import db
from app.core import apa, grounding, projects

ZH = {"id": 1, "lang": "zh", "type": "article", "title": "教師效能研究", "authors": [{"family": "王", "given": "小明"}, {"family": "李", "given": "大華"}],
      "year": "2020", "container": "教育學刊", "volume": "12", "issue": "3", "pages": "1-20", "doi": "", "url": "", "publisher": ""}
EN = {"id": 2, "lang": "en", "type": "article", "title": "Teacher burnout", "authors": [{"family": "Skaalvik", "given": "Einar M."}, {"family": "Skaalvik", "given": "S."}],
      "year": "2010", "container": "Teaching and Teacher Education", "volume": "26", "issue": "4", "pages": "1059--1069", "doi": "10.1016/j.tate.2009.11.001", "url": "", "publisher": ""}
THREE = {**EN, "id": 3, "authors": [{"family": f, "given": "A."} for f in ("Aa", "Bb", "Cc")]}


# ---- APA
def test_reference_formats():
    assert apa.reference(ZH) == "王小明、李大華（2020）。教師效能研究。**教育學刊**，**12**（3），1–20。"
    assert apa.reference(EN) == ("Skaalvik, E. M., & Skaalvik, S. (2010). Teacher burnout. *Teaching and Teacher Education*, *26*(4), 1059–1069. "
                                 "https://doi.org/10.1016/j.tate.2009.11.001")


def test_in_text_punctuation():
    by = {1: ZH, 2: EN, 3: THREE}
    assert apa.render("甲[@S1]", by) == "甲（王小明、李大華，2020）"
    assert apa.render("[@S1|n]指出", by) == "王小明與李大華（2020）指出"
    assert apa.render("甲[@S2;@S1:p.5]", by) == "甲（王小明、李大華，2020，頁 5；Skaalvik & Skaalvik, 2010）"
    assert apa.render("[@S3|n]", by) == "Aa et al.（2010）"
    assert "S99" in apa.render("[@S99]", by)


def test_same_author_year_suffix():
    a, b = {**ZH, "id": 7, "title": "甲"}, {**ZH, "id": 8, "title": "乙"}
    assert sorted(apa.suffixes([a, b, EN]).values()) == ["a", "b"]


def test_more_than_twenty_authors():
    many = {**EN, "authors": [{"family": f"A{i}", "given": "B"} for i in range(22)]}
    ref = apa.reference(many)
    assert ". . . A21, B." in ref and "A19," not in ref


def test_missing_author_moves_title_first():
    assert apa.reference({**ZH, "authors": []}).startswith("教師效能研究。（2020）。")


# ---- 防幻覺
def test_grounding_blocks_fabrication():
    src = [ZH, EN]
    assert grounding.check("研究指出如此[@S1]。", src)["ok"]
    assert grounding.check("如此[@S42]。", src)["unknown_ids"] == [42]
    assert grounding.check("如此[@S2]。", src, [1])["outside_ids"] == [2]
    r = grounding.check("如此（陳虛構，2019）。又如 Smith（2018）所言。", src)
    assert not r["ok"] and len(r["unmatched_manual"]) == 2
    assert grounding.check("如此（王小明、李大華，2020；Skaalvik & Skaalvik, 2010）。", src)["ok"]


def test_grounding_ignores_non_citation_parentheses():
    assert grounding.check("樣本（N = 2020）與問卷（見附錄一）共 5 題（共 2019 人）。", [ZH])["unmatched_manual"] == []


def test_grounding_warnings():
    r = grounding.check("研究顯示效果很好。本研究發現 45% 的人同意。", [ZH], context="樣本 300 人")
    assert r["uncited_claims"] == ["研究顯示效果很好。"] and r["unsupported_numbers"] == ["45%"]


# ---- 專案
def test_project_lifecycle(client, P):
    slug = P.split("/")[-1]
    client.post(f"{P}/sources", json={"title": "甲文獻", "year": "2020"})
    copy = client.post(f"{P}/copy", json={"name": "Second Copy"}).json()
    assert copy["slug"] != slug and copy["counts"]["sources"] == 1
    client.post(f"/api/projects/{copy['slug']}/sources", json={"title": "乙文獻"})
    assert client.get(P).json()["counts"]["sources"] == 1  # 副本互相獨立
    data = client.get(f"{P}/archive.zip").content
    r = client.post("/api/projects/import", files={"file": ("x.zip", data)}, data={"name": "Imported One"})
    assert r.json()["counts"]["sources"] == 1
    assert client.delete(P).status_code == 200 and client.get(P).status_code == 404


def test_import_rejects_zip_slip(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("project.sqlite", b"")
        z.writestr("sources/../../evil.txt", "x")
    before = client.get("/api/projects").json()
    assert client.post("/api/projects/import", files={"file": ("x.zip", buf.getvalue())}).status_code == 400
    assert client.get("/api/projects").json() == before


@pytest.mark.parametrize("slug", ["..", "%2e%2e", "A_B", ".trash"])
def test_bad_slug(client, slug):
    assert client.get(f"/api/projects/{slug}/sources").status_code in (400, 404)


def test_cross_origin_write_blocked(client):
    assert client.post("/api/projects", json={"name": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_settings_never_store_keys(client):
    assert client.put("/api/settings", json={"anthropic_api_key": "x"}).status_code == 400
    assert client.put("/api/settings", json={"provider": "anthropic"}).json()["provider"]["ready"] is False


# ---- 文獻庫
BIB = """@article{a, title={Teacher {Burnout} Study}, author={Lee, Ann and Wu, Bob}, journal={J Ed}, year={2019}, volume={3}, number={1}, pages={1--9},
 abstract={A survey of 300 teachers found burnout was negatively related to efficacy.}}"""
RIS = "TY  - JOUR\nTI  - 偏鄉教師社會支持研究\nAU  - 林怡君\nPY  - 2021\nJO  - 教育季刊\nVL  - 5\nSP  - 1\nEP  - 9\nAB  - 本研究以國小教師為對象，採問卷調查，有效樣本 256 份，以社會支持為自變項，以職業倦怠為依變項，結果顯示兩者呈負相關。\nER  - \n"


def up(client, P, name, data):
    return client.post(f"{P}/sources/upload", files=[("files", (name, data.encode() if isinstance(data, str) else data))]).json()


def test_import_formats_dedupe_and_extraction(client, P):
    assert len(up(client, P, "a.bib", BIB)["added"]) == 1
    assert len(up(client, P, "b.ris", RIS)["added"]) == 1
    assert len(up(client, P, "a.bib", BIB)["skipped"]) == 1
    assert up(client, P, "x.exe", "zz")["errors"]
    assert up(client, P, "bad.pdf", "not a pdf")["errors"]
    en, zh = client.get(f"{P}/sources").json()
    assert en["title"] == "Teacher Burnout Study" and en["sample_size"] == 300 and en["direction"] == "negative"
    assert zh["authors"] == [{"family": "林", "given": "怡君"}] and zh["sample_size"] == 256 and zh["method"] == "quantitative"
    assert {(v["name"], v["role"]) for v in zh["variables"]} >= {("社會支持", "iv"), ("職業倦怠", "dv")}


def test_search_modes(client, P):
    up(client, P, "b.ris", RIS)
    up(client, P, "note.txt", "這是一份講義。" + "後設認知策略能幫助學生監控理解。" * 5)
    for q, mode in (("後設認知", "fulltext"), ("認知", "fulltext"), ("後設認知策略", "vector"), ("後設認知", "hybrid")):
        hits = client.get(f"{P}/search", params={"q": q, "mode": mode}).json()
        assert hits and "後設認知" in hits[0]["text"], (q, mode)
    assert client.get(f"{P}/search", params={"q": '"; DROP', "mode": "hybrid"}).status_code == 200
    assert client.get(f"{P}/search", params={"q": "%%", "mode": "fulltext"}).json() == []
    assert client.post(f"{P}/search/reindex").json()["chunks"] >= 2


def test_edit_keeps_fulltext_and_delete_guard(client, P):
    up(client, P, "note.txt", "獨特字串甲乙丙丁。" * 3)
    sid = client.get(f"{P}/sources").json()[0]["id"]
    client.patch(f"{P}/sources/{sid}", json={"title": "新題名", "abstract": "新摘要"})
    assert client.get(f"{P}/search", params={"q": "甲乙丙丁", "mode": "fulltext"}).json()
    sec = first_section(client, P)
    client.put(f"{P}/sections/{sec}/blocks", json={"blocks": [{"text": f"引用[@S{sid}]"}]})
    assert client.delete(f"{P}/sources/{sid}").status_code == 409
    client.put(f"{P}/sections/{sec}/blocks", json={"blocks": []})
    assert client.delete(f"{P}/sources/{sid}").status_code == 200
    assert client.get(f"{P}/search", params={"q": "甲乙丙丁"}).json() == []


# ---- 寫作
def first_section(client, P):
    return client.get(f"{P}/outline").json()[0]["sections"][0]["id"]


def test_skeleton(client, P):
    ch = client.get(f"{P}/outline").json()
    assert [s["id"] for s in client.get(f"{P}/sections").json()] == [s["id"] for c in ch for s in c["sections"]]
    assert [c["title"] for c in ch] == ["緒論", "文獻探討", "研究方法", "研究結果", "討論、結論與建議"] and all(c["sections"] for c in ch)


def test_locked_block_is_immutable(client, P):
    sec = first_section(client, P)
    url = f"{P}/sections/{sec}/blocks"
    a, b = client.put(url, json={"blocks": [{"text": "甲"}, {"text": "乙，值得注意的是丙。"}]}).json()["blocks"]
    client.patch(f"{P}/blocks/{a['id']}/lock", json={"locked": True})
    keep = {"id": b["id"], "text": b["text"]}
    assert client.put(url, json={"blocks": [{"id": a["id"], "text": "改"}, keep]}).status_code == 409
    assert client.put(url, json={"blocks": [keep]}).status_code == 409
    assert client.post(f"{P}/revisions", json={"section_id": sec, "block_id": a["id"]}).status_code == 409
    r = client.put(url, json={"blocks": [keep, {"id": a["id"], "text": "甲"}]})  # 可移動位置
    assert [x["text"] for x in r.json()["blocks"]] == [b["text"], "甲"]


def test_offline_draft_uses_only_registered_content(client, P):
    sid = client.post(f"{P}/sources", json={"title": "甲", "authors": [{"literal": "林怡君"}], "year": "2021", "findings": "支持與倦怠呈負相關"}).json()["id"]
    sec = first_section(client, P)
    assert client.post(f"{P}/revisions", json={"section_id": sec}).status_code == 422  # 沒設定就不亂寫
    client.put(f"{P}/sections/{sec}/settings", json={"research_questions": "1. 支持與倦怠的關係？", "source_ids": [sid]})
    rev = client.post(f"{P}/revisions", json={"section_id": sec}).json()
    assert rev["report"]["ok"] and rev["report"]["cited_ids"] == [sid] and "支持與倦怠呈負相關" in rev["after_text"]
    assert client.get(f"{P}/sections/{sec}").json()["blocks"] == []  # 採納前不動正文
    assert len(client.post(f"{P}/revisions/{rev['id']}/accept", json={}).json()["blocks"]) == 2
    assert client.post(f"{P}/revisions/{rev['id']}/accept", json={}).status_code == 409
    assert client.put(f"{P}/sections/{sec}/settings", json={"source_ids": [999]}).status_code == 400


class FakeAI:
    name, is_ai, is_local = "fake", True, False
    reply = ""

    def generate(self, system, prompt, max_tokens=0):
        self.prompt = prompt
        return self.reply


def test_ai_hallucination_cannot_be_accepted(client, P, monkeypatch):
    from app.services import writing

    ai = FakeAI()
    monkeypatch.setattr(writing, "get_provider", lambda: ai)
    sid = client.post(f"{P}/sources", json={"title": "甲", "authors": [{"literal": "林怡君"}], "year": "2021"}).json()["id"]
    sec = first_section(client, P)
    ai.reply = f"真的[@S{sid}]。假的（Fakeman, 2022）。又假[@S77]。"
    rev = client.post(f"{P}/revisions", json={"section_id": sec}).json()
    assert "林怡君" in ai.prompt and rev["report"]["ok"] is False
    assert client.post(f"{P}/revisions/{rev['id']}/accept", json={}).status_code == 409
    assert client.post(f"{P}/revisions/{rev['id']}/accept", json={"text": f"真的[@S{sid}]。"}).status_code == 200


def test_stale_proposal_rejected(client, P):
    sec = first_section(client, P)
    url = f"{P}/sections/{sec}/blocks"
    b = client.put(url, json={"blocks": [{"text": "值得注意的是，甲。"}]}).json()["blocks"][0]
    rev = client.post(f"{P}/revisions", json={"section_id": sec, "block_id": b["id"]}).json()
    assert rev["after_text"] == "甲。"
    client.put(url, json={"blocks": [{"id": b["id"], "text": "使用者後來改了。"}]})
    assert client.post(f"{P}/revisions/{rev['id']}/accept", json={}).status_code == 409


# ---- 引用比對與匯出
def test_citation_report_and_docx(client, P):
    ids = [client.post(f"{P}/sources", json=s).json()["id"] for s in (
        {k: v for k, v in ZH.items() if k != "id"}, {k: v for k, v in EN.items() if k != "id"}, {"title": "沒人引用"})]
    sec = first_section(client, P)
    client.put(f"{P}/sections/{sec}/blocks", json={"blocks": [
        {"text": f"甲[@S{ids[0]}]，乙（Skaalvik & Skaalvik, 2010），丙（查無此人，1999）。"}, {"text": "- 一\n- 二", "type": "list"}]})
    r = client.get(f"{P}/citations/report").json()
    assert not r["ok"] and len(r["references"]) == 2 and [x["id"] for x in r["never_cited"]] == [ids[2]]
    assert [x["text"] for x in r["unmatched_manual"]] == ["查無此人，1999"]
    assert client.post(f"{P}/exports", json={}).status_code == 409
    assert client.post(f"{P}/citations/link-manual").json()["converted"] == 1
    assert f"[@S{ids[1]}]" in client.get(f"{P}/sections/{sec}").json()["blocks"][0]["text"]
    f = client.post(f"{P}/exports", json={"allow_issues": True, "title": "測試論文", "author": "某生"}).json()["file"]
    doc = Document(io.BytesIO(client.get(f"{P}/exports/{f}").content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "第一章　緒論" in text and "（王小明、李大華，2020）" in text and "[@S" not in text
    assert "沒人引用" not in text and "研究生：某生" in text
    assert client.post(f"{P}/exports", json={"allow_issues": True, "format": "md"}).status_code == 200


def test_docx_three_line_table(client, P):
    from docx.oxml.ns import qn

    from app.services.manuscript import three_line_table

    doc = Document()
    three_line_table(doc, "表 4-1", {"title": "摘要", "columns": [{"key": "a", "label": "變項", "align": "left"}, {"key": "p", "label": "p", "italic": True}],
                                    "rows": [{"a": "甲", "p": ".03"}, {"a": "乙", "p": "< .001"}], "note": "N = 10"})
    tb = doc.tables[0]
    edges = lambda c: {e.tag.split("}")[1] for e in c._tc.tcPr.find(qn("w:tcBorders"))}  # noqa: E731
    assert edges(tb.cell(0, 0)) == {"top", "bottom"} and edges(tb.cell(2, 0)) == {"bottom"}
    assert tb.cell(1, 0)._tc.tcPr.find(qn("w:tcBorders")) is None
    assert tb.cell(0, 1).paragraphs[0].runs[0].italic


# ---- 範例專案整條流程
def test_demo_project(client):
    r = client.post("/api/projects/demo")
    assert r.status_code == 200, r.text
    c = r.json()["counts"]
    assert c["sources"] == 9 and c["datasets"] == 1 and c["transcripts"] == 1 and c["analyses"] >= 4
    P = f"/api/projects/{r.json()['slug']}"
    assert client.get(f"{P}/citations/report").json()["ok"]
    for path in ("gaps", "arguments", "graph", "health", "joint-rows", "versions", "code-matrix", "deviant-cases/candidates"):
        assert client.get(f"{P}/{path}").status_code == 200, path
    f = client.post(f"{P}/exports", json={}).json()["file"]
    doc = Document(io.BytesIO(client.get(f"{P}/exports/{f}").content))
    assert len(doc.tables) >= 3


def test_significance_stars_in_docx_note():
    from app.services.manuscript import _rich

    p = Document().add_paragraph()
    _rich(p, r"\**p* < .05. \*\**p* < .01.")
    assert p.text == "*p < .05. **p < .01." and [r.text for r in p.runs if r.italic] == ["p", "p"]


def test_extra_hosts_are_exact(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("THESIS_STUDIO_HOME", str(tmp_path))
    monkeypatch.setenv("THESIS_ALLOWED_HOSTS", "mine-8321.app.github.dev,*")
    c = TestClient(create_app(), base_url="https://localhost")
    assert c.get("/api/projects").status_code == 401  # 線上一定要登入
    c.put("/api/auth/password", json={"new_password": "test-password-1"})
    cookie = {"Cookie": f"thesis_session={c.cookies['thesis_session']}"}
    get = lambda h: c.get("/api/projects", headers={"Host": h, **cookie}).status_code  # noqa: E731
    assert get("mine-8321.app.github.dev") == 200 and get("other-8321.app.github.dev") == 400
    post = lambda o: c.post("/api/projects", json={"name": ""}, headers={"Origin": o, **cookie}).status_code  # noqa: E731
    assert post("https://mine-8321.app.github.dev") == 422 and post("https://other-8321.app.github.dev") == 403


def test_project_outlines(client):
    for outline, want in (("survey", "不同背景變項之差異分析"), ("experiment", "教學設計與流程"), ("qualitative", "研究信實度"), ("mixed", "混合方法統整")):
        slug = client.post("/api/projects", json={"name": f"架構 {outline}", "outline": outline}).json()["slug"]
        with db.session(projects.db_path(slug)) as con:
            titles = [r["title"] for r in con.execute("SELECT title FROM sections")]
            assert con.execute("SELECT COUNT(*) FROM chapters").fetchone()[0] == 5
        assert want in titles
    for outline in projects.OUTLINES:
        slug = client.post("/api/projects", json={"name": f"類型 {outline}", "outline": outline}).json()["slug"]
        assert client.get(f"/api/projects/{slug}/guide").json() == {"type": outline, "done": []}
        with db.session(projects.db_path(slug)) as con:
            assert con.execute("SELECT COUNT(*) FROM chapters").fetchone()[0] == 5
    g = f"/api/projects/{slug}/guide"
    assert client.put(g, json={"type": "lab", "done": ["寫下研究問題"]}).json() == {"type": "lab", "done": ["寫下研究問題"]}
    assert client.get(g).json()["type"] == "lab" and client.put(g, json={"type": "bad"}).status_code == 422
    assert client.post("/api/projects", json={"name": "x", "outline": "bad"}).status_code == 422
