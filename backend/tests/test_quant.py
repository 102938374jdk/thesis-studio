"""量化 API 端到端與錯誤路徑。"""
from pathlib import Path

import pandas as pd

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "survey.csv"


def upload(client, P, data=None, name="survey.csv"):
    return client.post(f"{P}/datasets", files={"file": (name, data if data is not None else SAMPLE.read_bytes())})


def test_analysis_kinds(client):
    kinds = client.get("/api/analysis-kinds").json()
    assert len(kinds) == 21
    for k in kinds:
        assert {"kind", "label", "group", "description", "needs_dataset", "params"} <= set(k)


def test_dataset_transforms_analysis_flow(client, P):
    r = upload(client, P)
    assert r.status_code == 200, r.text
    ds = r.json()
    assert ds["n_rows"] == 160
    did = ds["id"]
    cols = {c["name"]: c for c in ds["columns"]}
    assert cols["se1"]["dtype"] == "numeric" and cols["gender"]["dtype"] == "text"
    url = f"{P}/datasets/{did}/transforms"
    r = client.post(url, json={"type": "reverse", "columns": ["se4"], "min": 1, "max": 5})
    assert r.status_code == 200, r.text
    r = client.post(url, json={"type": "mean", "name": "效能", "columns": ["se1", "se2", "se3", "se4_r", "se5"], "min_valid": 4})
    assert r.status_code == 200, r.text
    r = client.post(url, json={"type": "difference", "name": "diff", "minuend": "post_burnout", "subtrahend": "pre_burnout"})
    r = client.post(url, json={"type": "center", "name": "years_c", "column": "years"})
    assert len(r.json()["transforms"]) == 4
    pv = client.get(f"{P}/datasets/{did}/preview?limit=5").json()
    assert pv["total"] == 160 and len(pv["rows"]) == 5
    row = pv["rows"][0]
    assert row["se4_r"] == 6 - row["se4"] and "效能" in pv["columns"]

    # 被依賴的步驟不可刪；葉節點可以
    assert client.delete(f"{url}/0").status_code == 400
    assert len(client.delete(f"{url}/3").json()["transforms"]) == 3

    r = client.post(f"{P}/analyses", json={"dataset_id": did, "kind": "paired_t",
                                           "params": {"pre": "pre_burnout", "post": "post_burnout"}})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["plain"]["answer"] and a["plain"]["points"]
    assert a["title"] and a["result"]["tables"] and a["params"]["pre"] == "pre_burnout"
    assert client.get(f"{P}/analyses?kind=paired_t").json()[0]["id"] == a["id"]
    assert client.get(f"{P}/analyses/{a['id']}").json()["result"] == a["result"]

    r = client.post(f"{P}/analyses", json={"kind": "power", "params": {"test": "ttest_ind", "effect": 0.5}})
    assert r.status_code == 200 and r.json()["result"]["stats"]["n"] == 64 and r.json()["dataset_id"] is None

    assert client.delete(f"{P}/datasets/{did}").status_code == 200
    kept = client.get(f"{P}/analyses/{a['id']}").json()
    assert kept["dataset_id"] is None and kept["result"]["text"]
    assert client.delete(f"{P}/analyses/{a['id']}").status_code == 200
    assert client.get(f"{P}/analyses/{a['id']}").status_code == 404


def test_error_paths(client, P):
    assert upload(client, P, b"x", "a.txt").status_code == 400
    assert upload(client, P, b"a,b\n", "empty.csv").status_code == 400
    did = upload(client, P).json()["id"]
    url = f"{P}/datasets/{did}/transforms"
    for body in ({"type": "reverse", "columns": ["gender"], "min": 1, "max": 5},
                 {"type": "reverse", "columns": ["years"], "min": 1, "max": 5},
                 {"type": "mean", "name": "se1", "columns": ["se1"]},
                 {"type": "bogus"}):
        assert client.post(url, json=body).status_code == 400, body
    for body in ({"dataset_id": did, "kind": "correlation", "params": {"columns": ["gender", "se1"]}},
                 {"kind": "correlation", "params": {}},
                 {"dataset_id": did, "kind": "xxx", "params": {}}):
        r = client.post(f"{P}/analyses", json=body)
        assert r.status_code == 400 and r.json()["detail"], body
    assert client.post(f"{P}/analyses", json={"dataset_id": 999, "kind": "descriptives", "params": {}}).status_code == 404
    assert client.get(f"{P}/analyses").json() == []


def test_upload_formats_and_original_untouched(client, P, tmp_path):
    big5 = "性別,分數\n女,3\n男,4\n".encode("cp950")
    r = upload(client, P, big5, "big5.csv")
    assert r.status_code == 200 and [c["name"] for c in r.json()["columns"]] == ["性別", "分數"]
    pd.DataFrame({"a": [1, 2, 3]}).to_excel(tmp_path / "a.xlsx", index=False)
    assert upload(client, P, (tmp_path / "a.xlsx").read_bytes(), "a.xlsx").json()["n_rows"] == 3
    import pyreadstat

    pyreadstat.write_sav(pd.DataFrame({"q1": [1.0, 2.0]}), str(tmp_path / "a.sav"), column_labels=["第一題"])
    r = upload(client, P, (tmp_path / "a.sav").read_bytes(), "a.sav")
    assert r.json()["columns"][0]["label"] == "第一題"
    ds = upload(client, P).json()
    client.post(f"{P}/datasets/{ds['id']}/transforms", json={"type": "reverse", "columns": ["se4"], "min": 1, "max": 5})
    stored = next(tmp_path.rglob(ds["file_name"]))
    assert stored.read_bytes() == SAMPLE.read_bytes()
