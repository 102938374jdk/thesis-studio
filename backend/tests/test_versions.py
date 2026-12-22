from helpers import add_block, db_of, section_id


def text_of(P, bid):
    with db_of(P) as con:
        return con.execute("SELECT text FROM blocks WHERE id=?", (bid,)).fetchone()[0]


def test_snapshot_diff_restore_branch(client, P):
    sid = section_id(P, 1, "研究目的")
    bid = add_block(P, sid, "第一版文字")
    v1 = client.post(f"{P}/versions", json={"message": "v1"}).json()
    assert v1["changed"] and not client.post(f"{P}/versions", json={}).json()["changed"]
    with db_of(P) as con:
        con.execute("UPDATE blocks SET text='第二版文字' WHERE id=?", (bid,))
    d = client.get(f"{P}/versions/diff?a={v1['hash']}").json()
    assert d[0]["file"] == "ch01.md" and "第一版" in d[0]["before"] and "第二版" in d[0]["after"]
    assert client.post(f"{P}/versions/restore", json={"ref": v1["hash"]}).status_code == 200
    assert text_of(P, bid) == "第一版文字"
    messages = [c["message"] for c in client.get(f"{P}/versions").json()["commits"]]
    assert "還原前自動快照" in messages  # 第二版仍找得回來

    assert client.post(f"{P}/branches", json={"name": "draft-b"}).json()["current"] == "draft-b"
    with db_of(P) as con:
        con.execute("UPDATE blocks SET text='分支文字' WHERE id=?", (bid,))
    client.post(f"{P}/branches/switch", json={"name": "main"})
    assert text_of(P, bid) == "第一版文字"
    client.post(f"{P}/branches/switch", json={"name": "draft-b"})
    assert text_of(P, bid) == "分支文字"
    assert client.post(f"{P}/branches", json={"name": "bad name"}).status_code == 400
    assert client.get(f"{P}/versions/diff?a=deadbeef").status_code == 404
    assert client.get(f"{P}/versions/diff?a=--x").status_code == 400
