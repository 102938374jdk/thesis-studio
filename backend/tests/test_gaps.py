from app import config, db


def add_source(P, title, family, year="2020", method="quantitative", population="國中教師",
               direction="positive", variables=(("自我效能", "iv"), ("職業倦怠", "dv"))):
    path = config.workspaces_dir() / P.rsplit("/", 1)[-1] / "project.sqlite"
    with db.session(path) as con:
        sid = con.execute(
            "INSERT INTO sources(title,authors_json,year,method,population,direction) VALUES(?,?,?,?,?,?)",
            (title, db.dumps([{"family": family, "given": "明"}]), year, method, population, direction)).lastrowid
        con.executemany("INSERT INTO source_variables(source_id,name,role) VALUES(?,?,?)",
                        [(sid, n, r) for n, r in variables])
    return sid


def test_empty_library(client, P):
    r = client.get(f"{P}/gaps").json()
    assert r["gaps"] == [] and r["coverage"]["total"] == 0 and "僅反映庫內文獻" in r["notice"]


def test_conflict_and_gaps(client, P):
    a = add_source(P, "甲研究", "王", direction="negative", year="2012")
    b = add_source(P, "乙研究", "李", direction="positive", year="2013")
    add_source(P, "丙研究", "張", direction="", population="國小教師",
               variables=(("工作壓力", "iv"), ("工作滿意", "dv")), method="")
    r = client.get(f"{P}/gaps").json()
    pair = next(p for p in r["pairs"] if p["iv"] == "自我效能")
    assert pair["conflict"] and pair["positive"] == [b] and pair["negative"] == [a]
    types = {g["type"] for g in r["gaps"]}
    assert {"結論衝突", "對象", "方法", "年代", "變項組合"} <= types
    conflict = next(g for g in r["gaps"] if g["type"] == "結論衝突")
    assert conflict["strength"] == "強" and conflict["source_ids"] == [a, b]
    row, col = r["matrix"]["rows"].index("自我效能"), r["matrix"]["cols"].index("國中")
    assert r["matrix"]["cells"][row][col] == {"count": 2, "source_ids": [a, b]}
    assert "欄位未填" in r["notice"]
    g = client.get(f"{P}/arguments").json()
    assert {e["relation"] for e in g["edges"]} == {"support", "oppose"}
    assert sum(n["type"] == "claim" for n in g["nodes"]) == 1
