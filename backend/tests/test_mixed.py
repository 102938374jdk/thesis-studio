from app import db
from helpers import db_of


def test_auto_rows_and_candidates(client, P):
    rows = ["efficacy,burnout"] + [f"{i},{2 * i + (1 if i % 2 else -1) * 0.1}" for i in range(1, 30)]
    rows.append("15,90")  # 明顯離群
    ds = client.post(f"{P}/datasets", files={"file": ("d.csv", "\n".join(rows).encode(), "text/csv")}).json()
    with db_of(P) as con:
        con.execute("INSERT INTO analyses(dataset_id,kind,title,params_json,result_json) VALUES(?,?,?,?,?)",
                    (ds["id"], "regression", "自我效能預測職業倦怠",
                     db.dumps({"dv": "burnout", "predictors": ["efficacy"]}), db.dumps({"text": "迴歸敘述"})))
    code = client.post(f"{P}/codes", json={"name": "自我效能"}).json()
    client.post(f"{P}/codes", json={"name": "交通通勤"})
    for p, text in (("T01", "我覺得自我效能很重要，能幫我撐下去。"), ("T02", "通勤很遠。")):
        t = client.post(f"{P}/transcripts", json={"title": p, "participant": p, "text": text,
                                                  "deid_confirmed": True}).json()
        if p == "T01":
            client.post(f"{P}/codings", json={"transcript_id": t["id"], "code_id": code["id"],
                                              "start": 0, "end": 10})
    r = client.post(f"{P}/joint-rows/auto").json()
    assert len(r["created"]) == 1
    row = r["created"][0]
    assert row["relation"] == "undecided" and row["code_name"] == "自我效能" and row["quotes"]
    assert [c["name"] for c in r["unmatched_codes"]] == ["交通通勤"]
    assert client.post(f"{P}/joint-rows/auto").json()["created"] == []
    assert client.patch(f"{P}/joint-rows/{row['id']}", json={"relation": "bad"}).status_code == 400
    client.patch(f"{P}/joint-rows/{row['id']}", json={"relation": "divergence"})

    c = client.get(f"{P}/deviant-cases/candidates").json()
    assert [q["row"] for q in c["quant"]] == [30]
    assert c["qual"][0]["detail"].startswith("編碼「自我效能」")
    assert c["joint"][0]["joint_row_id"] == row["id"]
    d = client.post(f"{P}/deviant-cases", json={"title": "離群教師", "joint_row_id": row["id"]}).json()
    assert client.patch(f"{P}/deviant-cases/{d['id']}", json={"status": "explained"}).json()["status"] == "explained"
    client.delete(f"{P}/joint-rows/{row['id']}")
    assert client.get(f"{P}/deviant-cases").json()[0]["joint_row_id"] is None
