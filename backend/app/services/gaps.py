"""文獻缺口雷達：只依文獻庫欄位交叉比對，不推論庫外情形。"""
from __future__ import annotations

from datetime import date

from .. import db
from ..core import apa

METHODS = {"quantitative": "量化", "qualitative": "質性", "mixed": "混合方法", "review": "文獻回顧"}
DIRECTIONS = ("positive", "negative", "null", "mixed")
STAGES = [("幼兒", "幼兒園"), ("幼教", "幼兒園"), ("國小", "國小"), ("小學", "國小"), ("國中", "國中"),
          ("高中", "高中職"), ("高職", "高中職"), ("大學", "大專"), ("大專", "大專"), ("研究生", "大專")]


def population_group(text: str) -> str:
    t = (text or "").strip()
    found = list(dict.fromkeys(label for key, label in STAGES if key in t))
    return "跨教育階段" if len(found) > 1 else found[0] if found else t


def load(con) -> list[dict]:
    sources = db.all_dicts(con.execute("SELECT * FROM sources ORDER BY id"))
    by_id = {s["id"]: s for s in sources}
    for s in sources:
        s["variables"] = []
    for r in con.execute("SELECT source_id,name,role FROM source_variables ORDER BY id"):
        if r["name"].strip():
            by_id[r["source_id"]]["variables"].append((r["name"].strip(), r["role"]))
    return sources


def _pairs(sources: list[dict]) -> dict[tuple[str, str], dict]:
    pairs: dict[tuple[str, str], dict] = {}
    for s in sources:
        ivs = dict.fromkeys(n for n, r in s["variables"] if r == "iv")
        dvs = dict.fromkeys(n for n, r in s["variables"] if r == "dv")
        for iv in ivs:
            for dv in dvs:
                p = pairs.setdefault((iv, dv), {"all": [], **{d: [] for d in DIRECTIONS}})
                p["all"].append(s["id"])
                if s["direction"] in DIRECTIONS:
                    p[s["direction"]].append(s["id"])
    return pairs


def _conflict(p: dict) -> bool:
    return bool((p["positive"] and p["negative"]) or (p["null"] and (p["positive"] or p["negative"])))


def analyse(con) -> dict:
    src = load(con)
    by_var: dict[str, list[dict]] = {}
    for s in src:
        for name in dict.fromkeys(n for n, _ in s["variables"]):
            by_var.setdefault(name, []).append(s)
    rows = sorted(by_var, key=lambda v: (-len(by_var[v]), v))[:20]
    pops = [population_group(s["population"]) for s in src if s["population"].strip()]
    cols = sorted(set(pops), key=lambda p: (-pops.count(p), p))[:10]

    def cell(v: str, c: str) -> dict:
        ids = [s["id"] for s in by_var[v] if population_group(s["population"]) == c]
        return {"count": len(ids), "source_ids": ids}

    methods = [{"method": k, "count": sum(s["method"] == k for s in src),
                "source_ids": [s["id"] for s in src if s["method"] == k]} for k in METHODS]
    pairs = _pairs(src)

    gaps: list[dict] = []

    def gap(typ: str, title: str, detail: str, ids: list[int], strength: str) -> None:
        gaps.append({"type": typ, "title": title, "detail": detail, "source_ids": ids, "strength": strength})

    for (iv, dv), p in pairs.items():
        if _conflict(p):
            counts = "、".join(f"{label} {len(p[k])} 篇" for k, label in
                              (("positive", "正向"), ("negative", "負向"), ("null", "不顯著"), ("mixed", "混合")) if p[k])
            gap("結論衝突", f"「{iv}」與「{dv}」的結論不一致",
                f"庫內研究結果分歧（{counts}），可探討對象、測量或調節變項是否造成差異。",
                p["all"], "強" if p["positive"] and p["negative"] else "中")

    main = [v for v in rows if len(by_var[v]) >= 2][:8]
    this_year = date.today().year
    for v in main:
        ss = by_var[v]
        ids = [s["id"] for s in ss]
        have = {population_group(s["population"]) for s in ss if s["population"].strip()}
        missing = [c for c in cols if c not in have]
        if have and missing:
            gap("對象", f"「{v}」尚缺部分研究對象",
                f"探討「{v}」的文獻以{'、'.join(sorted(have))}為對象，尚無以{'、'.join(missing)}為對象者。",
                ids, "中" if len(ss) >= 3 else "弱")
        used = {s["method"] for s in ss if s["method"]}
        if used and not used & {"qualitative", "mixed"}:
            gap("方法", f"「{v}」缺少質性或混合方法研究",
                f"庫內 {len(ss)} 篇探討「{v}」的文獻中，沒有質性或混合方法設計。", ids, "中")
        elif used and not used & {"quantitative", "mixed"}:
            gap("方法", f"「{v}」缺少量化研究",
                f"庫內 {len(ss)} 篇探討「{v}」的文獻中，沒有量化或混合方法設計。", ids, "中")
        years = [int(s["year"][:4]) for s in ss if s["year"][:4].isdigit()]
        if years and max(years) <= this_year - 5:
            gap("年代", f"「{v}」缺少近五年研究", f"庫內最新一篇發表於 {max(years)} 年。", ids,
                "強" if max(years) <= this_year - 10 else "中")

    ivs = [v for v in main if any(k[0] == v for k in pairs)]
    dvs = [v for v in main if any(k[1] == v for k in pairs)]
    for iv in ivs:
        for dv in dvs:
            if iv != dv and (iv, dv) not in pairs and (dv, iv) not in pairs:
                ids = sorted({s["id"] for v in (iv, dv) for s in by_var[v]})
                gap("變項組合", f"尚無研究直接檢驗「{iv}」與「{dv}」",
                    "兩變項在庫內各有研究，但沒有以前者為自變項、後者為依變項的文獻。", ids, "中")
    for (iv, dv), p in pairs.items():
        if len(p["all"]) >= 2 and not any(
                r in ("mediator", "moderator") for s in src if s["id"] in p["all"] for _, r in s["variables"]):
            gap("變項組合", f"「{iv}→{dv}」的作用機制未被探討",
                "相關文獻均未納入中介或調節變項。", p["all"], "弱")

    coverage = {
        "total": len(src),
        "with_method": sum(bool(s["method"]) for s in src),
        "with_population": sum(bool(s["population"].strip()) for s in src),
        "with_variables": sum(bool(s["variables"]) for s in src),
        "with_direction": sum(bool(s["direction"]) for s in src),
    }
    notice = f"缺口僅反映庫內文獻（目前 {len(src)} 筆），不代表整個研究領域沒有相關研究，請再以資料庫檢索確認。"
    labels = {"with_method": "研究方法", "with_population": "研究對象", "with_variables": "變項", "with_direction": "結論方向"}
    lacking = [f"{v} {len(src) - coverage[k]} 筆" for k, v in labels.items() if coverage[k] < len(src)]
    if lacking:
        notice += f"欄位未填：{'、'.join(lacking)}，補齊後判讀較可靠。"
    order = {"強": 0, "中": 1, "弱": 2}
    return {
        "coverage": coverage,
        "matrix": {"rows": rows, "cols": cols, "cells": [[cell(v, c) for c in cols] for v in rows]},
        "methods": methods,
        "pairs": [{"iv": iv, "dv": dv, **{d: p[d] for d in DIRECTIONS}, "conflict": _conflict(p)}
                  for (iv, dv), p in pairs.items()],
        "gaps": sorted(gaps, key=lambda g: order[g["strength"]])[:40],
        "notice": notice,
    }


def arguments(con) -> dict:
    """主張＝「X 與 Y 呈正向關聯」：正向支持、負向反對。"""
    src = load(con)
    by_id = {s["id"]: s for s in src}
    nodes, edges, used = [], [], {}
    relation = {"positive": "support", "negative": "oppose", "null": "null", "mixed": "mixed"}
    for n, ((iv, dv), p) in enumerate(_pairs(src).items(), 1):
        links = [(sid, rel) for d, rel in relation.items() for sid in p[d]]
        if not links:
            continue
        nodes.append({"id": f"claim{n}", "type": "claim", "label": f"{iv}與{dv}呈正向關聯"})
        for sid, rel in links:
            used[sid] = by_id[sid]
            edges.append({"from": f"s{sid}", "to": f"claim{n}", "relation": rel})
    nodes += [{"id": f"s{i}", "type": "source", "source_id": i, "label": apa.in_text(s, True)}
              for i, s in sorted(used.items())]
    return {"nodes": nodes, "edges": edges}
