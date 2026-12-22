"""混合方法：聯合展示表草稿配對與矛盾案例候選。"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import db
from . import coding

GENERIC = set("分析 相關 迴歸 回歸 檢定 描述 統計 差異 結果 量表 研究 變項 樣本 平均 得分 分數 模型 效果 教師 學生 "
              "皮爾森 多元 層次 獨立 配對 信度 因素 構面 總分 前測 後測 顯著".split())
# 只描述資料或量表品質、沒有變項關係可對照的分析
DESCRIPTIVE_KINDS = {"descriptives", "frequencies", "reliability", "efa", "cfa", "assumptions", "power",
                     "item_analysis", "one_sample_t", "multiple_response", "goodness_of_fit", "rater_agreement",
                     "common_method", "data_check"}
REGRESSION_KINDS = ("regression", "hierarchical_regression", "moderation", "mediation")


def _flatten(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [x for k, val in v.items() for x in [str(k), *_flatten(val)]]
    if isinstance(v, list):
        return [x for i in v for x in _flatten(i)]
    return []


def _terms(texts: list[str]) -> set[str]:
    out: set[str] = set()
    for t in texts:
        out.update(w for w in coding.keywords(t) if w not in GENERIC)
    return out


def quotes_for(con, code_id: int, limit: int = 3) -> list[dict]:
    ids = coding.subtree(con, code_id)
    return db.all_dicts(con.execute(
        "SELECT g.id,g.quote,t.participant,t.title FROM codings g JOIN transcripts t ON t.id=g.transcript_id "
        f"WHERE g.code_id IN ({','.join('?' * len(ids))}) ORDER BY g.id LIMIT ?", (*ids, limit)))


def auto_match(con) -> dict:
    analyses = db.all_dicts(con.execute("SELECT * FROM analyses WHERE kind NOT LIKE 'qual_%' ORDER BY id"))
    codes = db.all_dicts(con.execute("SELECT * FROM codes ORDER BY id"))
    labels: dict[int, dict[str, str]] = {
        d["id"]: {c["name"]: c.get("label") or "" for c in d["columns"]}
        for d in db.all_dicts(con.execute("SELECT id,columns_json FROM datasets"))}
    code_info = []
    for c in codes:
        quotes = quotes_for(con, c["id"], 50)
        head = f"{c['name']} {c['description']}"
        code_info.append((c, head, " ".join(q["quote"] for q in quotes), quotes))
    existing = {(r["analysis_id"], r["code_id"]) for r in con.execute("SELECT analysis_id,code_id FROM joint_rows")}
    created, matched_a, matched_c = [], set(), set()
    matched_a.update(a for a, _ in existing)
    matched_c.update(c for _, c in existing)
    taken = {c for _, c in existing}
    best: dict[int, tuple[int, dict, dict, list]] = {}  # 每個編碼只取最相關的一個分析；同分取較新的
    for a in analyses:
        if a["kind"] in DESCRIPTIVE_KINDS:
            continue
        names = _flatten(list(a["params"].values()))
        col = labels.get(a["dataset_id"], {})
        terms = _terms([a["title"], *names, *[col.get(n, "") for n in names]])
        for c, head, body, quotes in code_info:
            score = sum(2 if t in head else 1 if t in body else 0 for t in terms)
            if score >= 2 and c["id"] not in taken and score >= best.get(c["id"], (0,))[0]:
                best[c["id"]] = (score, a, c, quotes)
    for _, a, c, quotes in best.values():
        quant = (str(a["result"].get("text") or "").strip() or a["title"]).replace("*", "")
        qual = (f"「{quotes[0]['quote']}」（{quotes[0]['participant'] or quotes[0]['title']}）"
                if quotes else c["description"])
        created.append(con.execute(
            "INSERT INTO joint_rows(theme,analysis_id,quant_finding,code_id,qual_finding) VALUES(?,?,?,?,?)",
            (c["name"], a["id"], quant[:300], c["id"], qual)).lastrowid)
        matched_a.add(a["id"])
        matched_c.add(c["id"])
    return {
        "created": created,
        "unmatched_analyses": [{"id": a["id"], "title": a["title"]} for a in analyses if a["id"] not in matched_a],
        "unmatched_codes": [{"id": c["id"], "name": c["name"]} for c in codes if c["id"] not in matched_c],
    }


def _outliers(df, kind: str, p: dict) -> list[tuple[int, float, str]]:
    """重建該分析的 OLS，回傳 |標準化殘差| > 2.5 的 (列號, z, 依變項)。"""
    if kind in ("regression", "hierarchical_regression"):
        y = p.get("dv")
        x = _flatten(p.get("predictors")) if kind == "regression" else [
            c for b in (p["blocks"].values() if isinstance(p.get("blocks"), dict) else p.get("blocks") or [])
            for c in _flatten(b)]
    else:
        y = p.get("y")
        x = [p.get("x"), p.get("m" if kind == "mediation" else "w"), *_flatten(p.get("covariates"))]
    x = [c for c in dict.fromkeys(x) if c in df.columns]
    if y not in df.columns or not x:
        return []
    data = df[[y, *x]].dropna()
    if not all(np.issubdtype(t, np.number) for t in data.dtypes):
        return []
    X = data[x].to_numpy(float)
    if kind == "moderation" and len(x) >= 2:
        inter = (X[:, 0] - X[:, 0].mean()) * (X[:, 1] - X[:, 1].mean())
        X = np.column_stack([X, inter])
    X = np.column_stack([np.ones(len(X)), X])
    dof = len(X) - X.shape[1]
    if dof <= 0:
        return []
    Y = data[y].to_numpy(float)
    resid = Y - X @ np.linalg.lstsq(X, Y, rcond=None)[0]
    sd = np.sqrt(resid @ resid / dof)
    if sd < 1e-9:
        return []
    return [(int(i) + 1, float(r / sd), y) for i, r in zip(data.index, resid) if abs(r / sd) > 2.5]


def candidates(con, root: Path) -> dict:
    from fastapi import HTTPException

    from ..routers.quant import load_frame

    quant, seen = [], set()
    for a in db.all_dicts(con.execute("SELECT * FROM analyses WHERE dataset_id IS NOT NULL ORDER BY id")):
        if a["kind"] not in REGRESSION_KINDS:
            continue
        ds = db.row_to_dict(con.execute("SELECT * FROM datasets WHERE id=?", (a["dataset_id"],)).fetchone())
        try:
            df, _ = load_frame(root, ds)
        except HTTPException:  # 資料檔遺失或轉換失效：略過該分析
            continue
        for row, z, dv in _outliers(df, a["kind"], a["params"]):
            if (ds["id"], row, dv) not in seen:
                seen.add((ds["id"], row, dv))
                quant.append({"dataset_id": ds["id"], "row": row,
                              "label": f"{ds['name']} 第 {row} 筆",
                              "detail": f"「{a['title']}」中「{dv}」的標準化殘差 z = {z:.2f}，與模型預測明顯不符。"})
    qual = []
    if con.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0] >= 2:
        for r in con.execute(
                "SELECT c.name, t.id, t.title, t.participant FROM codings g JOIN codes c ON c.id=g.code_id "
                "JOIN transcripts t ON t.id=g.transcript_id GROUP BY c.id HAVING COUNT(DISTINCT "
                "CASE WHEN t.participant='' THEN 't'||t.id ELSE t.participant END)=1 ORDER BY t.id,c.id"):
            qual.append({"transcript_id": r["id"], "title": r["title"],
                         "detail": f"編碼「{r['name']}」僅出現於受訪者 {r['participant'] or r['title']}。"})
    names = {"divergence": "量化與質性結果相互矛盾", "silence": "僅單一方法有發現"}
    joint = [{"joint_row_id": r["id"], "theme": r["theme"], "detail": names[r["relation"]]}
             for r in con.execute("SELECT * FROM joint_rows WHERE relation IN ('divergence','silence') ORDER BY id")]
    return {"quant": quant[:50], "qual": qual, "joint": joint}
