from helpers import add_block, section_id

ALL = ["methodologist", "theorist", "practitioner", "apa_police"]


def run(client, P, sid, personas=ALL):
    return client.post(f"{P}/reviews/run", json={"section_id": sid, "personas": personas}).json()["reviews"]


def test_each_persona_finds_real_problems(client, P):
    sid = section_id(P, 3, "研究對象與抽樣")
    add_block(P, sid, "本研究邀請國中教師填答問卷，以了解工作壓力如何導致倦怠。學者指出壓力值得關注（虛構人, 2020）。")
    add_block(P, sid, "迴歸結果 p = .000,達顯著水準。")
    found = run(client, P, sid)
    by = {p: " ".join(r["comment"] for r in found if r["persona"] == p) for p in ALL}
    assert "樣本數" in by["methodologist"] and "抽樣方法" in by["methodologist"] and "因果" in by["methodologist"]
    assert "虛構人" in by["apa_police"] and ".000" in by["apa_police"] and "半形" in by["apa_police"]
    assert all(by[p] for p in ALL)

    ch5 = section_id(P, 5, "實務建議")
    add_block(P, ch5, "建議應加強重視此一議題。")
    r = run(client, P, ch5, ["practitioner"])
    assert any("口號" in x["comment"] and "應加強" in x["comment"] and x["suggestion"] for x in r)

    ch2 = section_id(P, 2, "理論基礎")
    add_block(P, ch2, "自我效能會影響教師面對工作時的投入程度，投入程度較高者通常較能持續面對困難情境，也比較願意嘗試新的教學作法與班級管理策略。")
    r = run(client, P, ch2, ["theorist"])
    assert any("理論" in x["comment"] for x in r) and any("沒有任何文獻支持" in x["comment"] for x in r)


def test_rerun_replaces_open_only_and_status(client, P):
    sid = section_id(P, 1, "研究背景與動機")
    empty = run(client, P, sid, ["theorist"])
    assert len(empty) == 1 and "尚無正文" in empty[0]["comment"]
    client.patch(f"{P}/reviews/{empty[0]['id']}", json={"status": "dismissed"})
    run(client, P, sid, ["theorist"])
    run(client, P, sid, ["theorist"])
    rows = client.get(f"{P}/reviews?section_id={sid}").json()
    assert sorted(r["status"] for r in rows) == ["dismissed", "open"]
    assert client.post(f"{P}/reviews/run", json={"section_id": sid, "personas": ["x"]}).status_code == 400


def test_apply_respects_lock(client, P):
    sid = section_id(P, 2, "理論基礎")
    bid = add_block(P, sid, "研究指出壓力很大,需要注意。", locked=1)
    r = next(x for x in run(client, P, sid, ["apa_police"]) if x["block_id"] == bid)
    assert client.post(f"{P}/reviews/{r['id']}/apply").status_code == 409
    from helpers import db_of

    with db_of(P) as con:
        con.execute("UPDATE blocks SET locked=0")
    rev = client.post(f"{P}/reviews/{r['id']}/apply")
    assert rev.status_code == 200 and rev.json()["block_id"] == bid


def test_ai_reviews_are_validated(client, P):
    from app.services import reviewers
    from helpers import db_of

    sid = section_id(P, 2, "理論基礎")
    bid = add_block(P, sid, "原始段落內容。")

    class Fake:
        def generate(self, *a, **k):
            return (f'[{{"block_id":{bid},"severity":"minor","comment":"可用","suggestion":"改寫"}},'
                    '{"block_id":99999,"severity":"minor","comment":"段落不屬於本節","suggestion":""},'
                    f'{{"block_id":{bid},"severity":"minor","comment":"補引用","suggestion":"引用[@S99]"}}]')

    with db_of(P) as con:
        out = reviewers.ai_reviews(con, Fake(), {"id": sid, "title": "理論基礎", "chapter": 2}, "theorist")
    assert [x["comment"] for x in out] == ["可用"]
