"""集群分析：Ward 階層法與 K 平均法；可先依群組（如行政區、學校）取平均再分群。"""
from __future__ import annotations

import numpy as np
from scipy import stats as st
from scipy.cluster.hierarchy import dendrogram, fcluster, linkage

from .base import AnalysisError, check, complete, f2, fp, nz, par, register, result, table

MAX_WARD, MAX_LEAVES = 3000, 40


def _kmeans(Z, k):
    from sklearn.cluster import KMeans

    return KMeans(n_clusters=k, n_init=20, random_state=42).fit(Z).labels_


@register("cluster", "集群分析", "分群", "依分數型態把人或單位分成幾類；含輪廓係數、凝聚過程與樹狀圖",
          [par("columns", "分群變項", "columns", numeric_only=True), par("unit", "分析單位", "column", False, help="例如行政區或學校：先算各單位平均再分群。留空則以每一筆資料分群。"),
           par("k", "群數", "number", False, help="留空時選輪廓係數最高的群數（2–6 群）。"),
           par("method", "方法", "select", False, "ward", [("ward", "Ward 階層法"), ("kmeans", "K 平均法")])])
def cluster(df, p):
    from sklearn.metrics import silhouette_score

    cols, unit, method = p["columns"], p["unit"], p["method"]
    if unit in cols:
        raise AnalysisError("分析單位不可同時是分群變項。")
    d, note = complete(df, cols + ([unit] if unit else []), 6, varying=cols)
    if unit:
        g = d.groupby(unit, sort=True)
        X, names, sizes = g[cols].mean(), [f"{u:g}" if isinstance(u, float) else str(u) for u in g.groups], g.size().to_numpy()
        note += f"以「{unit}」的平均數為單位，共 {len(X)} 個。"
    else:
        X, names, sizes = d[cols], [f"第 {i + 1} 筆" for i in d.index], None
    n = len(X)
    if n < 5:
        raise AnalysisError(f"只有 {n} 個{'「' + unit + '」' if unit else '樣本'}，至少要 5 個才能分群。")
    if method == "ward" and n > MAX_WARD:
        raise AnalysisError(f"Ward 階層法最多處理 {MAX_WARD} 筆，請改用 K 平均法。")
    raw = X.to_numpy(float)
    sd = raw.std(axis=0, ddof=1)
    if (sd <= 1e-12).any():
        raise AnalysisError(f"「{cols[int(np.argmin(sd))]}」在各單位之間完全相同，請移除。")
    Z = (raw - raw.mean(axis=0)) / sd
    distinct = len(np.unique(Z.round(10), axis=0))
    top = min(6, distinct - 1)
    if top < 2:
        raise AnalysisError("資料的變化太少，無法分群。")
    L = linkage(Z, "ward") if method == "ward" else None
    cut = (lambda k: fcluster(L, k, "maxclust")) if method == "ward" else (lambda k: _kmeans(Z, k))
    if p["k"]:
        k = int(p["k"])
        if k != p["k"] or not 2 <= k <= min(10, distinct - 1):
            raise AnalysisError(f"群數必須是 2 到 {min(10, distinct - 1)} 的整數。")
    options = {}
    for q in sorted({*range(2, top + 1), *([k] if p["k"] else [])}):
        lab = cut(q)
        if len(np.unique(lab)) == q:
            options[q] = (lab, float(silhouette_score(Z, lab)))
    if p["k"] and k not in options:
        raise AnalysisError(f"這份資料無法分成 {k} 群，請減少群數。")
    if not options:
        raise AnalysisError("這份資料無法穩定分群。")
    if not p["k"]:
        k = max(options, key=lambda q: options[q][1])
    lab, sil = options[k]
    # 依整體分數高低重新編號，第 1 群最高
    rank = sorted(np.unique(lab), key=lambda c: -Z[lab == c].mean())
    member = np.array([rank.index(c) + 1 for c in lab])

    groups, rows = [], []
    for c in range(1, k + 1):
        m = member == c
        groups.append({"cluster": c, "n": int(m.sum()), "means": dict(zip(cols, raw[m].mean(axis=0))), "z": dict(zip(cols, Z[m].mean(axis=0))),
                       "members": [x for x, y in zip(names, m) if y] if unit or n <= 60 else []})
        rows.append({"c": f"第 {c} 群", "n": str(int(m.sum())), **{f"m{i}": f"{f2(raw[m, i].mean())} ({f2(raw[m, i].std(ddof=1)) if m.sum() > 1 else '—'})" for i in range(len(cols))}})
    arow = []
    if min(x["n"] for x in groups) >= 2 and n > k:
        for i, c in enumerate(cols):
            F, pv = st.f_oneway(*[raw[member == q, i] for q in range(1, k + 1)])
            ssb = sum((member == q).sum() * (raw[member == q, i].mean() - raw[:, i].mean()) ** 2 for q in range(1, k + 1))
            arow.append({"v": c, "f": f2(F), "df": f"{k - 1}, {n - k}", "p": fp(pv), "es": nz(ssb / ((raw[:, i] - raw[:, i].mean()) ** 2).sum())})
    checks = [check("分群清楚程度", "pass" if sil >= .5 else "warn", f"平均輪廓係數 = {nz(sil)}",
                    "" if sil >= .5 else "群與群的界線不算清楚，請搭配理論與樹狀圖判斷。" if sil >= .25 else "幾乎看不出自然的分群，不建議把結果當成真實存在的類型。")]
    tiny = [x["cluster"] for x in groups if x["n"] < max(2, .05 * n)]
    if tiny:
        checks.append(check("人數過少的群", "warn", "、".join(f"第 {c} 群只有 {groups[c - 1]['n']} 個" for c in tiny), "可能是極端值自成一群，請回頭檢查資料。"))
    tables = [table("各群平均數與標準差", [("c", "群"), ("n", "n", 1)] + [(f"m{i}", c) for i, c in enumerate(cols)], rows, f"{note} 數值為 *M*（*SD*）；分群前已標準化。"),
              table("不同群數的輪廓係數", [("k", "群數"), ("s", "平均輪廓係數")], [{"k": f"{q} 群{'（採用）' if q == k else ''}", "s": nz(v[1])} for q, v in options.items()], "越接近 1 表示分得越清楚。")]
    if unit or n <= 60:
        tables.append(table("各群成員", [("c", "群"), ("m", "成員")], [{"c": f"第 {x['cluster']} 群", "m": "、".join(x["members"])} for x in groups]))
    if arow:
        tables.append(table("各群差異", [("v", "變項"), ("f", "F", 1), ("df", "df", 1), ("p", "p", 1), ("es", "η²")], arow,
                            "分群本來就會讓各群差異最大化，*F* 與 *p* 只能描述哪些變項區分力較高，不能當作假設檢定。"))
    figures = [{"type": "bar", "title": "各群的分數型態（標準化，0 為平均）", "x": "name", "series": [f"第 {x['cluster']} 群" for x in groups],
                "data": [{"name": c, **{f"第 {x['cluster']} 群": x["z"][c] for x in groups}} for c in cols]}]
    if method == "ward":
        last = L[-min(10, n - 1):]
        tables.append(table("凝聚過程（最後階段）", [("s", "階段"), ("k", "合併後群數"), ("h", "係數"), ("d", "增加量")],
                            [{"s": str(n - len(last) + i), "k": str(len(last) - i), "h": f2(r[2], 3), "d": f2(r[2] - last[i - 1][2], 3) if i else "—"} for i, r in enumerate(last)],
                            "係數為 Ward 合併距離；增加量突然變大之前，是適合停止合併的位置。"))
        t = dendrogram(L, no_plot=True, labels=names, truncate_mode="lastp" if n > MAX_LEAVES else None, p=30)
        # 四點折線：x 為合併距離，y 為葉節點位置（0 起算）
        figures.append({"type": "dendrogram", "title": "樹狀圖", "leaves": [str(x) for x in t["ivl"]], "max": float(L[-1, 2]),
                        "cut": float((L[-k, 2] + L[-k + 1, 2]) / 2),
                        "links": [[[a, (b - 5) / 10] for a, b in zip(h, y)] for h, y in zip(t["dcoord"], t["icoord"])]})
    who = lambda x: f"（{'、'.join(x['members'])}）" if unit and len(x["members"]) <= 20 else ""
    text = (f"以{'、'.join(cols)}的標準化分數進行{'Ward 階層' if method == 'ward' else ' K 平均'}集群分析（{'單位為' + unit + '，' if unit else ''}*n* = {n}），"
            f"{'依輪廓係數' if not p['k'] else ''}分為 {k} 群，平均輪廓係數為 {nz(sil)}。"
            + "；".join(f"第 {x['cluster']} 群 {x['n']} 個{who(x)}，" + "、".join(f"{c} *M* = {f2(v)}" for c, v in x["means"].items()) for x in groups) + "。")
    return result(tables, figures, checks, text, {"k": k, "n": n, "silhouette": sil, "silhouettes": {q: v[1] for q, v in options.items()},
                                                  "clusters": groups, "membership": member if n <= 3000 else [], "unit": unit})
