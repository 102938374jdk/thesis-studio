"""描述統計、次數分配、信度、EFA、相關、卡方、前提假設體檢。"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st
from sklearn.decomposition import FactorAnalysis
from statsmodels.stats.outliers_influence import variance_inflation_factor

from .base import (AnalysisError, alt, check, complete, f2, fdf, fp, nz, par, pt, register, result,
                   stars, table)

MAX_FIGURES = 8


def histogram(s: pd.Series, title: str) -> dict:
    counts, edges = np.histogram(s.to_numpy(float), bins=min(10, max(5, int(np.sqrt(len(s))))))
    return {"type": "histogram", "title": title,
            "data": [{"bin": f"{a:.1f}–{b:.1f}", "count": int(n)} for n, a, b in zip(counts, edges[:-1], edges[1:])]}


def normality(x) -> tuple[str, float, float, str]:
    """回傳 (status, 統計量, p, 說明)。p<.05 但偏態峰度輕微 → warn。"""
    x = np.asarray(x, float)
    if len(x) < 3 or np.ptp(x) == 0:
        return "warn", np.nan, np.nan, "樣本過少或為常數，無法檢定"
    if len(x) <= 5000:
        w, p = st.shapiro(x)
        label = "*W*"
    else:
        w, p = st.normaltest(x)
        label = "*K*²"
    sk, ku = st.skew(x), st.kurtosis(x)
    status = "pass" if p >= .05 else "warn" if abs(sk) < 2 and abs(ku) < 7 else "fail"
    return status, float(w), float(p), f"{label} = {f2(w)}, {pt(p)}，偏態 {f2(sk)}、峰度 {f2(ku)}"


def vif_values(X: pd.DataFrame) -> dict[str, float]:
    A = np.column_stack([np.ones(len(X)), X.to_numpy(float)])
    with np.errstate(divide="ignore", invalid="ignore"):
        return {c: float(variance_inflation_factor(A, i + 1)) for i, c in enumerate(X.columns)}


def vif_check(vifs: dict[str, float]) -> dict:
    worst = max(vifs.values(), key=lambda v: v if np.isfinite(v) else np.inf)
    status = "pass" if worst < 5 else "warn" if worst < 10 else "fail"
    detail = "、".join(f"{k} = {f2(v) if np.isfinite(v) else '∞'}" for k, v in vifs.items())
    return check("共線性（VIF）", status, detail,
                 "" if status == "pass" else "考慮刪除或合併高度相關的預測變項；交互作用項請先中心化。")


@register("descriptives", "描述統計", "描述", "平均數、標準差、偏態與峰度，可分組",
          [par("columns", "數值變項", "columns", numeric_only=True), par("group", "分組變項", "column", False)])
def descriptives(df, p):
    cols, group = p["columns"], p["group"]
    rows, figures, stats = [], [], {}
    groups = [("", df)]
    if group:
        groups = [(str(g), d) for g, d in df.dropna(subset=[group]).groupby(group, sort=True)]
        if not 1 <= len(groups) <= 30:
            raise AnalysisError(f"分組變項「{group}」的組數需介於 1 至 30。")
    means = {c: {"name": c} for c in cols}
    for gname, d in groups:
        for c in cols:
            x = d[c].dropna().astype(float)
            if x.empty:
                raise AnalysisError(f"欄位「{c}」{'在組別「' + gname + '」' if gname else ''}沒有任何有效數值。")
            v = {"n": len(x), "mean": x.mean(), "sd": x.std(ddof=1), "median": x.median(), "min": x.min(),
                 "max": x.max(), "skew": x.skew(), "kurtosis": x.kurt()}
            rows.append({"var": c, "group": gname, "n": str(len(x)), "m": f2(v["mean"]), "sd": f2(v["sd"]),
                         "mdn": f2(v["median"]), "min": f2(v["min"]), "max": f2(v["max"]),
                         "skew": f2(v["skew"]), "kurt": f2(v["kurtosis"])})
            stats[f"{gname}|{c}" if group else c] = v
            means[c][gname or "mean"] = v["mean"]
    columns = [("var", "變項")] + ([("group", group)] if group else []) + [
        ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("mdn", "Mdn", 1), ("min", "最小值"), ("max", "最大值"),
        ("skew", "偏態"), ("kurt", "峰度")]
    series = [g for g, _ in groups] if group else ["mean"]
    figures.append({"type": "bar", "title": "平均數比較", "x": "name", "series": series, "data": list(means.values())})
    figures += [histogram(df[c].dropna(), f"{c} 分配") for c in cols[:MAX_FIGURES]]
    parts = [f"{r['var']}{'（' + r['group'] + '）' if group else ''}的平均數為 {r['m']}（*SD* = {r['sd']}，*n* = {r['n']}）"
             for r in rows[:12]]
    return result([table("描述統計摘要表", columns, rows, "各變項以其有效樣本計算。")], figures,
                  text="；".join(parts) + "。", stats=stats)


@register("frequencies", "次數分配", "描述", "類別或量尺變項的次數與百分比",
          [par("columns", "變項", "columns")])
def frequencies(df, p):
    tables, figures, texts, stats = [], [], [], {}
    for c in p["columns"]:
        s = df[c]
        n = int(s.notna().sum())
        if n == 0:
            raise AnalysisError(f"欄位「{c}」全部缺失。")
        if s.nunique() > 50:
            raise AnalysisError(f"欄位「{c}」有 {s.nunique()} 個相異值，不適合次數分配；請改用描述統計。")
        vc = s.value_counts().sort_index() if pd.api.types.is_numeric_dtype(s) else s.value_counts()
        cum, rows, data = 0, [], []
        for val, k in vc.items():
            cum += int(k)
            name = f"{val:g}" if isinstance(val, (float, np.floating)) else str(val)
            rows.append({"v": name, "n": str(int(k)), "pct": f2(k / n * 100), "cum": f2(cum / n * 100)})
            data.append({"name": name, "count": int(k)})
        tables.append(table(f"{c} 次數分配表", [("v", c), ("n", "n", 1), ("pct", "%"), ("cum", "累積 %")], rows,
                            f"有效 *N* = {n}，缺失 {len(s) - n} 筆。"))
        figures.append({"type": "bar", "title": c, "x": "name", "series": ["count"], "data": data})
        top = max(data, key=lambda d: d["count"])
        texts.append(f"{c}之有效樣本 {n} 人，以「{top['name']}」最多（*n* = {top['count']}，{f2(top['count'] / n * 100)}%）")
        stats[c] = {str(d["name"]): d["count"] for d in data}
    return result(tables, figures[:MAX_FIGURES], text="；".join(texts) + "。", stats=stats)


def cronbach(X: np.ndarray) -> float:
    k = X.shape[1]
    total = X.sum(axis=1).var(ddof=1)
    return float(k / (k - 1) * (1 - X.var(axis=0, ddof=1).sum() / total)) if total > 0 else np.nan


def omega(X: np.ndarray) -> float:
    """單因子 McDonald's ω。"""
    if X.shape[1] < 3:
        return np.nan
    fa = FactorAnalysis(n_components=1, svd_method="lapack", max_iter=5000, tol=1e-8).fit(X - X.mean(axis=0))
    lam, psi = fa.components_[0], fa.noise_variance_
    s2 = lam.sum() ** 2
    return float(s2 / (s2 + psi.sum()))


@register("reliability", "信度分析", "量表", "Cronbach's α、McDonald's ω、校正後題總相關與刪題後 α",
          [par("columns", "量表題項", "columns", numeric_only=True, help="反向題請先用反向計分產生 _r 欄後選用。")])
def reliability(df, p):
    cols = p["columns"]
    if len(cols) < 2:
        raise AnalysisError("信度分析至少需要 2 個題項。")
    d, note = complete(df, cols, 3)
    X = d.to_numpy(float)
    a, w = cronbach(X), omega(X)
    if not np.isfinite(a):
        raise AnalysisError("量表總分沒有變異（可能有題目互為反向而未反向計分），無法計算 α。")
    rows, checks, items = [], [], {}
    for i, c in enumerate(cols):
        rest = np.delete(X, i, axis=1)
        r = float(np.corrcoef(X[:, i], rest.sum(axis=1))[0, 1]) if rest.sum(axis=1).std() > 0 else np.nan
        ad = cronbach(rest) if len(cols) > 2 else np.nan
        items[c] = {"item_total_r": r, "alpha_if_deleted": ad}
        rows.append({"item": c, "m": f2(X[:, i].mean()), "sd": f2(X[:, i].std(ddof=1)), "r": nz(r), "ad": nz(ad)})
    neg = [c for c, v in items.items() if v["item_total_r"] < 0]
    if neg:
        checks.append(check("題項方向", "fail", f"{'、'.join(neg)} 與其他題總分呈負相關",
                            "疑似反向題尚未反向計分，請先做反向計分再重跑。"))
    weak = [c for c, v in items.items() if 0 <= v["item_total_r"] < .30]
    if weak:
        checks.append(check("題總相關", "warn", f"{'、'.join(weak)} 校正後題總相關低於 .30", "檢視題意是否偏離構念。"))
    checks.append(check("內部一致性", "pass" if a >= .7 else "warn" if a >= .6 else "fail", f"α = {nz(a)}",
                        "" if a >= .7 else "α 低於 .70，請檢查題項品質或題數。"))
    level = "良好" if a >= .8 else "可接受" if a >= .7 else "偏低" if a >= .6 else "不足"
    text = f"本量表共 {len(cols)} 題，Cronbach's *α* = {nz(a)}" + (
        f"，McDonald's *ω* = {nz(w)}" if np.isfinite(w) else "（題數少於 3，未估計 *ω*）") + f"，內部一致性{level}（*N* = {len(d)}）。"
    return result(
        [table("信度摘要", [("k", "題數"), ("a", "α", 1), ("w", "ω", 1)],
               [{"k": str(len(cols)), "a": nz(a), "w": nz(w)}], note),
         table("題項分析", [("item", "題項"), ("m", "M", 1), ("sd", "SD", 1), ("r", "校正後題總相關"), ("ad", "刪題後 α")], rows, note)],
        checks=checks, text=text, stats={"alpha": a, "omega": w, "n": len(d), "items": items})


@register("efa", "探索性因素分析", "量表", "KMO、Bartlett 球形檢定與轉軸後因素負荷",
          [par("columns", "題項", "columns", numeric_only=True),
           par("n_factors", "因素數", "number", False, help="留空以特徵值大於 1 決定。"),
           par("rotation", "轉軸", "select", False, "varimax", [("varimax", "Varimax（直交）"), ("oblimin", "Oblimin（斜交，因素可相關）"), ("quartimax", "Quartimax"), ("none", "不轉軸")])])
def efa(df, p):
    cols = p["columns"]
    if len(cols) < 3:
        raise AnalysisError("因素分析至少需要 3 個題項。")
    d, note = complete(df, cols, max(len(cols) + 2, 10))
    n, k = len(d), len(cols)
    R = np.corrcoef(d.to_numpy(float), rowvar=False)
    sign, logdet = np.linalg.slogdet(R)
    if sign <= 0 or np.linalg.eigvalsh(R).min() < 1e-8:
        raise AnalysisError("相關矩陣奇異（有題項完全重複或可由其他題線性組合），請移除重複題項或總分欄。")
    inv = np.linalg.inv(R)
    partial = -inv / np.sqrt(np.outer(np.diag(inv), np.diag(inv)))
    off = ~np.eye(k, dtype=bool)
    r2, q2 = (R[off] ** 2).sum(), (partial[off] ** 2).sum()
    kmo = float(r2 / (r2 + q2))
    chi = float(-(n - 1 - (2 * k + 5) / 6) * logdet)
    dof = k * (k - 1) // 2
    bp = float(st.chi2.sf(chi, dof))
    eig = np.sort(np.linalg.eigvalsh(R))[::-1]
    nf = int(p["n_factors"]) if p["n_factors"] is not None else max(1, int((eig > 1).sum()))
    if not 1 <= nf < k:
        raise AnalysisError(f"因素數必須介於 1 與 {k - 1}。")
    Z = st.zscore(d.to_numpy(float), axis=0, ddof=1)
    rot = None if p["rotation"] == "none" or nf == 1 else p["rotation"]
    fa = FactorAnalysis(n_components=nf, rotation=None if rot == "oblimin" else rot, svd_method="lapack", max_iter=5000, tol=1e-6).fit(Z)
    L = fa.components_.T
    phi = np.eye(nf)
    if rot == "oblimin":
        from statsmodels.multivariate.factor_rotation import rotate_factors

        L, T = rotate_factors(L, "oblimin", 0, "oblique")
        phi = T.T @ T
    flip = np.where(L.sum(axis=0) < 0, -1, 1)
    L, phi = L * flip, phi * np.outer(flip, flip)
    seq = np.argsort(-np.diag(phi @ L.T @ L))
    L, phi = L[:, seq], phi[np.ix_(seq, seq)]
    h2 = np.diag(L @ phi @ L.T)
    keys = [f"f{i + 1}" for i in range(nf)]
    order = sorted(range(k), key=lambda i: (int(np.argmax(np.abs(L[i]))), -np.max(np.abs(L[i]))))
    rows = [{"item": cols[i], **{keys[j]: nz(L[i, j]) for j in range(nf)}, "h2": nz(h2[i])} for i in order]
    ss = np.diag(phi @ L.T @ L)
    var_rows = [{"f": f"因素{j + 1}", "ss": f2(ss[j]), "pct": f2(ss[j] / k * 100), "cum": f2(ss[:j + 1].sum() / k * 100)}
                for j in range(nf)]
    checks = [check("抽樣適切性（KMO）", "pass" if kmo >= .7 else "warn" if kmo >= .5 else "fail", f"KMO = {nz(kmo)}",
                    "" if kmo >= .7 else "KMO 偏低，因素分析結果需保守解讀。"),
              check("Bartlett 球形檢定", "pass" if bp < .05 else "fail", f"χ²({dof}) = {f2(chi)}, {pt(bp)}",
                    "" if bp < .05 else "題項間相關不足，不建議進行因素分析。")]
    if n < 5 * k:
        checks.append(check("樣本量", "warn", f"N/題數 = {f2(n / k)}", "一般建議每題至少 5 至 10 位受試者。"))
    text = (f"KMO 值為 {nz(kmo)}，Bartlett 球形檢定{'達' if bp < .05 else '未達'}顯著，χ²({dof}) = {f2(chi)}，{pt(bp)}。"
            f"以最大概似法抽取 {nf} 個因素{'並進行 ' + rot + ' 轉軸' if rot else ''}，累積解釋變異量為 {f2(ss.sum() / k * 100)}%。")
    return result(
        [table("因素負荷量", [("item", "題項")] + [(c, f"因素{i + 1}") for i, c in enumerate(keys)] + [("h2", "共同性")], rows, note),
         *([table("因素間相關", [("f", "因素")] + [(c, f"因素{i + 1}") for i, c in enumerate(keys)],
                  [{"f": f"因素{i + 1}", **{keys[j]: "—" if i == j else nz(phi[i, j]) for j in range(nf)}} for i in range(nf)])]
           if rot == "oblimin" else []),
         table("解釋變異量", [("f", "因素"), ("ss", "平方和負荷量"), ("pct", "變異 %"), ("cum", "累積 %")], var_rows)],
        [{"type": "line", "title": "陡坡圖", "x": "n", "series": ["eigenvalue"],
          "data": [{"n": i + 1, "eigenvalue": float(v)} for i, v in enumerate(eig)]}],
        checks, text,
        {"kmo": kmo, "bartlett_chi2": chi, "bartlett_df": dof, "bartlett_p": bp, "n": n, "n_factors": nf,
         "eigenvalues": eig, "loadings": {cols[i]: L[i] for i in range(k)}, "factor_corr": phi})


@register("correlation", "相關分析", "關聯", "Pearson／Spearman／Kendall 相關矩陣",
          [par("columns", "數值變項", "columns", numeric_only=True),
           par("method", "方法", "select", False, "pearson", [("pearson", "Pearson"), ("spearman", "Spearman"), ("kendall", "Kendall")])])
def correlation(df, p):
    cols, method = p["columns"], p["method"]
    if len(cols) < 2:
        raise AnalysisError("相關分析至少需要 2 個變項。")
    d, note = complete(df, cols, 4)
    fn = {"pearson": st.pearsonr, "spearman": st.spearmanr, "kendall": st.kendalltau}[method]
    sym = {"pearson": "r", "spearman": "ρ", "kendall": "τ"}[method]
    k = len(cols)
    R, P = np.eye(k), np.zeros((k, k))
    pairs = []
    for i in range(k):
        for j in range(i):
            r, pv = fn(d[cols[i]], d[cols[j]])
            R[i, j] = R[j, i] = r
            P[i, j] = P[j, i] = pv
            pairs.append({"a": cols[j], "b": cols[i], "r": float(r), "p": float(pv)})
    rows = []
    for i, c in enumerate(cols):
        row = {"var": f"{i + 1}. {c}", "m": f2(d[c].mean()), "sd": f2(d[c].std(ddof=1))}
        for j in range(k):
            row[f"c{j}"] = "—" if i == j else nz(R[i, j]) + stars(P[i, j]) if j < i else ""
        rows.append(row)
    checks = []
    if method == "pearson":
        bad = [(c, normality(d[c])) for c in cols]
        bad = [(c, s) for c, s in bad if s[0] != "pass"]
        if bad:
            status = "fail" if any(s[0] == "fail" for _, s in bad) else "warn"
            checks.append(check("常態性", status, "；".join(f"{c}：{s[3]}" for c, s in bad),
                                "分配偏離常態，可改用 Spearman 等級相關對照。",
                                alt("correlation", "改用 Spearman", {"columns": cols, "method": "spearman"})))
        else:
            checks.append(check("常態性", "pass", "各變項 Shapiro–Wilk 檢定未拒絕常態"))
    parts = [f"{x['a']}與{x['b']}{'呈顯著' + ('正' if x['r'] > 0 else '負') + '相關' if x['p'] < .05 else '之相關未達顯著'}"
             f"（*{sym}* = {nz(x['r'])}，{pt(x['p'])}）" for x in pairs[:15]]
    extra = f"（其餘 {len(pairs) - 15} 組見表）" if len(pairs) > 15 else ""
    figures = [{"type": "heatmap", "title": "相關係數矩陣", "labels": cols, "matrix": R}]
    if k == 2:
        x, y = d[cols[0]].to_numpy(float), d[cols[1]].to_numpy(float)
        b, a = np.polyfit(x, y, 1)
        figures.append({"type": "scatter", "title": "散布圖", "xLabel": cols[0], "yLabel": cols[1],
                        "data": [{"x": u, "y": v} for u, v in zip(x[:500], y[:500])],
                        "line": [{"x": u, "y": a + b * u} for u in (x.min(), x.max())]})
    return result(
        [table("各變項之平均數、標準差與相關矩陣",
               [("var", "變項"), ("m", "M", 1), ("sd", "SD", 1)] + [(f"c{j}", str(j + 1)) for j in range(k)], rows,
               note + " \\**p* < .05. \\*\\**p* < .01. \\*\\*\\**p* < .001.")],
        figures, checks, "；".join(parts) + extra + f"。（*N* = {len(d)}）",
        {"n": len(d), "method": method, "pairs": pairs})


@register("chi_square", "卡方檢定", "關聯", "兩類別變項之獨立性檢定與 Cramér's V",
          [par("row", "列變項", "column"), par("col", "欄變項", "column")])
def chi_square(df, p):
    a, b = p["row"], p["col"]
    if a == b:
        raise AnalysisError("列變項與欄變項不可相同。")
    d, note = complete(df, [a, b], 5)
    ct = pd.crosstab(d[a], d[b])
    if ct.shape[0] > 30 or ct.shape[1] > 30:
        raise AnalysisError("類別數超過 30，不適合做卡方檢定；請先合併類別。")
    chi, pv, dof, exp = st.chi2_contingency(ct.to_numpy(), correction=False)
    n = len(d)
    v = float(np.sqrt(chi / (n * (min(ct.shape) - 1))))
    keys = [f"c{j}" for j in range(ct.shape[1])]
    rows = [{"v": str(idx), **{keys[j]: f"{int(x)}（{f2(x / row.sum() * 100)}%）" for j, x in enumerate(row)},
             "total": str(int(row.sum()))} for idx, row in zip(ct.index, ct.to_numpy())]
    low = float((exp < 5).mean())
    stats = {"chi2": chi, "df": dof, "p": pv, "cramers_v": v, "n": n, "min_expected": exp.min()}
    checks = [check("期望次數", "pass" if low == 0 else "warn" if low <= .2 else "fail",
                    f"期望次數 < 5 的格子占 {f2(low * 100)}%，最小值 {f2(exp.min())}",
                    "" if low == 0 else ("2×2 表請改看 Fisher 精確檢定結果。" if ct.shape == (2, 2) else "請合併稀少類別後重新分析。"))]
    text = (f"{a}與{b}之獨立性檢定結果{'達' if pv < .05 else '未達'}顯著，χ²({dof}, *N* = {n}) = {f2(chi)}，{pt(pv)}，"
            f"Cramér's *V* = {nz(v)}，{'兩變項有顯著關聯' if pv < .05 else '無足夠證據顯示兩變項有關聯'}。")
    if ct.shape == (2, 2):
        fisher = float(st.fisher_exact(ct.to_numpy())[1])
        stats["fisher_p"] = fisher
        text += f"Fisher 精確檢定 {pt(fisher)}。"
    return result(
        [table("交叉表", [("v", f"{a} \\ {b}")] + [(k, str(c)) for k, c in zip(keys, ct.columns)] + [("total", "合計")], rows, note),
         table("卡方檢定", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1), ("v", "Cramér's V")],
               [{"chi": f2(chi), "df": str(dof), "p": fp(pv), "v": nz(v)}])],
        [{"type": "bar", "title": "次數分布", "x": "name", "series": [str(c) for c in ct.columns],
          "data": [{"name": str(i), **{str(c): int(ct.loc[i, c]) for c in ct.columns}} for i in ct.index]}],
        checks, text, stats)


@register("assumptions", "前提假設體檢", "診斷", "常態性、變異數同質性、VIF 共線性，違反時建議替代方法",
          [par("columns", "數值變項", "columns", numeric_only=True), par("group", "分組變項", "column", False)])
def assumptions(df, p):
    cols, group = p["columns"], p["group"]
    checks, rows, stats = [], [], {}
    groups = None
    if group:
        if group in cols:
            raise AnalysisError("分組變項不可同時列為數值變項。")
        groups = sorted(df[group].dropna().unique(), key=str)
        if not 2 <= len(groups) <= 20:
            raise AnalysisError(f"分組變項「{group}」需有 2 至 20 組。")
    for c in cols:
        d, _ = complete(df, [c] + ([group] if group else []), 3, varying=[c])
        parts = [(str(g), d[d[group] == g][c].to_numpy(float)) for g in groups] if group else [("", d[c].to_numpy(float))]
        parts = [(g, x) for g, x in parts if len(x)]
        res = [(g, normality(x)) for g, x in parts]
        for g, (status, w, pv, _) in res:
            rows.append({"var": c, "group": g, "test": "Shapiro–Wilk", "stat": f2(w), "p": fp(pv), "status": status})
        worst = max((r[1][0] for r in res), key=["pass", "warn", "fail"].index)
        stats[f"normality|{c}"] = {g or "all": {"W": w, "p": pv} for g, (_, w, pv, _) in res}
        alternative = None
        if worst != "pass":
            if group and len(groups) == 2:
                alternative = alt("mannwhitney", "改用 Mann–Whitney U", {"dv": c, "group": group})
            elif group:
                alternative = alt("kruskal", "改用 Kruskal–Wallis", {"dv": c, "group": group})
            elif len(cols) > 1:
                alternative = alt("correlation", "改用 Spearman 相關", {"columns": cols, "method": "spearman"})
        checks.append(check(f"常態性（{c}）", worst, "；".join(f"{g + '：' if g else ''}{s[3]}" for g, s in res),
                            "" if worst == "pass" else "偏離常態時建議改用無母數方法或以 bootstrap 信賴區間佐證。", alternative))
        if group:
            usable = [x for _, x in parts if len(x) >= 2]
            if len(usable) >= 2:
                lw, lp = st.levene(*usable, center="median")
                stats[f"levene|{c}"] = {"W": lw, "p": lp}
                rows.append({"var": c, "group": "各組", "test": "Levene", "stat": f2(lw), "p": fp(lp),
                             "status": "pass" if lp >= .05 else "fail"})
                a = None
                if lp < .05:
                    a = (alt("independent_t", "改用 Welch t 檢定", {"dv": c, "group": group}) if len(groups) == 2
                         else alt("anova", "改用 Welch ANOVA", {"dv": c, "group": group}))
                checks.append(check(f"變異數同質性（{c}）", "pass" if lp >= .05 else "fail", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                                    "" if lp >= .05 else "各組變異不等，請採用 Welch 校正。", a))
            else:
                checks.append(check(f"變異數同質性（{c}）", "warn", "每組至少需 2 筆資料才能檢定"))
    if len(cols) >= 2:
        d, _ = complete(df, cols, len(cols) + 2)
        v = vif_values(d)
        stats["vif"] = v
        checks.append(vif_check(v))
        rows += [{"var": c, "group": "", "test": "VIF", "stat": f2(x), "p": "—",
                  "status": "pass" if x < 5 else "warn" if x < 10 else "fail"} for c, x in v.items()]
    zh = {"pass": "通過", "warn": "留意", "fail": "違反"}
    for r in rows:
        r["status"] = zh[r["status"]]
    bad = [c["name"] for c in checks if c["status"] != "pass"]
    text = "前提假設體檢結果：" + (f"{'、'.join(bad)}需留意或未通過。" if bad else "所檢查之各項假設均未被違反。")
    return result([table("前提假設檢查表", [("var", "變項"), ("group", "組別"), ("test", "檢定"), ("stat", "統計量"),
                                          ("p", "p", 1), ("status", "判定")], rows,
                         "缺失值依各檢定所用變項做 listwise 排除；VIF 以所有所選變項互為預測計算。")],
                  checks=checks, text=text, stats=stats)
