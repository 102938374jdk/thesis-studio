"""實驗與調查設計：重複量數、Friedman、二因子、混合設計、背景差異總表、MANOVA、邏輯斯迴歸。"""
from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats as st
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.oneway import anova_oneway

from .base import AnalysisError, alt, check, complete, f2, fdf, fp, nz, par, pt, register, result, table
from .compare import _group_bar, _groups, _levene
from .data import label_of
from .descriptive import normality, vif_check, vif_values

ADJUST = {"bonferroni": "Bonferroni", "holm": "Holm"}


def _adjust(ps, method="holm") -> list[float]:
    return [float(x) for x in multipletests(ps, method=method)[1]] if len(ps) else []


def _line(title, names, series: dict):
    return {"type": "line", "title": title, "x": "name", "series": list(series),
            "data": [{"name": n, **{s: v[i] for s, v in series.items()}} for i, n in enumerate(names)]}


def _contrasts(k: int) -> np.ndarray:
    """(k−1)×k 正交單範對比。"""
    q = np.linalg.qr(np.column_stack([np.ones(k), np.eye(k)[:, :k - 1]]))[0]
    return q[:, 1:].T


def _sphericity(E: np.ndarray, df_e: int, N: int) -> dict:
    """E：誤差的對比 SSCP 矩陣。回傳 Mauchly W 與 GG／HF ε。"""
    p = len(E)
    if p == 1:
        return {"w": 1.0, "chi2": 0.0, "df": 0, "p": None, "gg": 1.0, "hf": 1.0}
    S = E / df_e
    gg = float(np.trace(S) ** 2 / (p * np.trace(S @ S)))
    den = p * (df_e - p * gg)
    hf = min(1.0, float((N * p * gg - 2) / den)) if den > 0 else 1.0
    sign, logdet = np.linalg.slogdet(S)
    out = {"w": None, "chi2": None, "df": p * (p + 1) // 2 - 1, "p": None, "gg": gg, "hf": hf}
    if sign > 0 and df_e >= p:
        lw = logdet - p * np.log(np.trace(S) / p)
        chi = float(-(df_e - (2 * p * p + p + 2) / (6 * p)) * lw)
        out.update(w=float(np.exp(lw)), chi2=chi, p=float(st.chi2.sf(chi, out["df"])))
    return out


def _epsilon(sp: dict) -> tuple[float, str]:
    """球形假設違反（或無法檢定）時採用的校正。"""
    if sp["df"] == 0 or (sp["p"] is not None and sp["p"] >= .05):
        return 1.0, "假設球形"
    return (sp["gg"], "Greenhouse–Geisser") if sp["gg"] < .75 else (sp["hf"], "Huynh–Feldt")


def _within(src, ss, df1, sse, df2, sp) -> tuple[dict, list[dict]]:
    """受試者內效果：回傳 (統計量, 三種校正的表格列)。"""
    F = (ss / df1) / (sse / df2)
    eta = ss / (ss + sse)
    eps, used = _epsilon(sp)
    rows = []
    for name, e in (("假設球形", 1.0), ("Greenhouse–Geisser", sp["gg"]), ("Huynh–Feldt", sp["hf"])):
        if name != "假設球形" and sp["df"] == 0:
            continue
        rows.append({"src": src, "c": name + ("（採用）" if name == used and sp["df"] else ""), "ss": f2(ss),
                     "df": f"{fdf(df1 * e)}, {fdf(df2 * e)}", "f": f2(F), "p": fp(st.f.sf(F, df1 * e, df2 * e)), "es": nz(eta)})
    s = {"F": F, "df1": df1 * eps, "df2": df2 * eps, "p": float(st.f.sf(F, df1 * eps, df2 * eps)), "partial_eta2": eta,
         "correction": used, "p_uncorrected": float(st.f.sf(F, df1, df2))}
    return s, rows


WITHIN_COLS = [("src", "來源"), ("c", "球形校正"), ("ss", "SS", 1), ("df", "df", 1), ("f", "F", 1), ("p", "p", 1), ("es", "淨 η²")]


def _sph_table(sp):
    return table("Mauchly 球形檢定", [("w", "W", 1), ("chi", "χ²"), ("df", "df", 1), ("p", "p", 1), ("gg", "GG ε"), ("hf", "HF ε")],
                 [{"w": nz(sp["w"]), "chi": f2(sp["chi2"]), "df": str(sp["df"]), "p": fp(sp["p"]), "gg": nz(sp["gg"]), "hf": nz(sp["hf"])}])


def _sph_check(sp):
    if sp["df"] == 0:
        return check("球形假設", "pass", "只有兩次測量，球形假設自動成立")
    ok = sp["p"] is not None and sp["p"] >= .05
    detail = "人數太少，無法檢定" if sp["p"] is None else f"Mauchly *W* = {nz(sp['w'])}, {pt(sp['p'])}"
    return check("球形假設", "pass" if ok else "warn", detail, "" if ok else f"已採用 {_epsilon(sp)[1]} 校正後的自由度與 p 值。")


def _repeated(df, p, min_cols=3):
    cols = p["columns"]
    if len(cols) < min_cols:
        raise AnalysisError(f"請至少選 {min_cols} 個測量欄位（同一群人每次測量各一欄）。")
    d, note = complete(df, cols, len(cols) + 1, varying=[])
    return cols, d.to_numpy(float), note


def _rm_core(X: np.ndarray):
    n, k = X.shape
    Z = X @ _contrasts(k).T
    zbar = Z.mean(axis=0)
    E = (Z - zbar).T @ (Z - zbar)
    ss, sse = float(n * zbar @ zbar), float(np.trace(E))
    if sse <= 1e-10 * max(ss, 1):
        raise AnalysisError("每個人各次的變化完全相同，沒有誤差變異，無法檢定。")
    return ss, sse, E


def _repeated_table(cols, X, note):
    rows = [{"v": c, "n": str(len(X)), "m": f2(X[:, i].mean()), "sd": f2(X[:, i].std(ddof=1)), "mdn": f2(np.median(X[:, i]))}
            for i, c in enumerate(cols)]
    return table("各次測量描述統計", [("v", "測量"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("mdn", "Mdn", 1)], rows, note)


def _sig_pairs(posthoc, key="mean_diff"):
    return [f"{x['a']}{'高於' if x[key] > 0 else '低於'}{x['b']}" for x in posthoc if x["p"] < .05]


@register("rm_anova", "單因子重複量數變異數分析", "比較", "同一群人測量三次以上；含球形檢定、GG／HF 校正與事後比較",
          [par("columns", "各次測量", "columns", numeric_only=True, help="依時間或條件順序勾選，至少 3 欄。"),
           par("adjust", "事後比較校正", "select", False, "bonferroni", list(ADJUST.items()))])
def rm_anova(df, p):
    cols, X, note = _repeated(df, p)
    n, k = X.shape
    ss, sse, E = _rm_core(X)
    sp = _sphericity(E, n - 1, n)
    s, rows = _within("測量時間／條件", ss, k - 1, sse, (k - 1) * (n - 1), sp)
    rows.append({"src": "誤差", "c": "", "ss": f2(sse), "df": str((k - 1) * (n - 1)), "f": "", "p": "", "es": ""})
    posthoc = []
    for i, j in combinations(range(k), 2):
        diff = X[:, i] - X[:, j]
        pv = float(st.ttest_rel(X[:, i], X[:, j]).pvalue) if np.ptp(diff) else (0.0 if diff[0] else 1.0)
        posthoc.append({"a": cols[i], "b": cols[j], "mean_diff": diff.mean(), "p": pv})
    for x, q in zip(posthoc, _adjust([x["p"] for x in posthoc], p["adjust"])):
        x["p"] = q
    res = [normality(X[:, i]) for i in range(k)]
    worst = max((r[0] for r in res), key=["pass", "warn", "fail"].index)
    checks = [_sph_check(sp),
              check("各次測量常態性", worst, "；".join(f"{c}：{r[3]}" for c, r in zip(cols, res)),
                    "" if worst == "pass" else "偏離常態，建議以 Friedman 檢定對照。",
                    None if worst == "pass" else alt("friedman", "改用 Friedman 檢定", {"columns": cols}))]
    text = (f"單因子重複量數變異數分析顯示，{len(cols)} 次測量間的差異{'達' if s['p'] < .05 else '未達'}顯著"
            + (f"（採 {s['correction']} 校正）" if s["correction"] != "假設球形" else "")
            + f"，*F*({fdf(s['df1'])}, {fdf(s['df2'])}) = {f2(s['F'])}，{pt(s['p'])}，淨 η² = {nz(s['partial_eta2'])}。")
    if s["p"] < .05:
        sig = _sig_pairs(posthoc)
        text += f"{ADJUST[p['adjust']]} 事後比較顯示：{'；'.join(sig)}。" if sig else "校正後事後比較未發現顯著的兩兩差異。"
    tables = [_repeated_table(cols, X, note), table("重複量數變異數分析摘要表", WITHIN_COLS, rows), _sph_table(sp),
              table(f"事後比較（{ADJUST[p['adjust']]}）", [("pair", "比較"), ("md", "平均差"), ("p", "校正後 p")],
                    [{"pair": f"{x['a']} − {x['b']}", "md": f2(x["mean_diff"]), "p": fp(x["p"])} for x in posthoc])]
    return result(tables, [_line("各次測量平均數", cols, {"mean": X.mean(axis=0)})], checks, text,
                  {**s, "epsilon_gg": sp["gg"], "epsilon_hf": sp["hf"], "mauchly_w": sp["w"], "mauchly_p": sp["p"],
                   "n": n, "means": dict(zip(cols, X.mean(axis=0))), "posthoc": posthoc})


@register("friedman", "Friedman 檢定", "比較", "重複量數的無母數檢定，含 Kendall's W 與事後比較",
          [par("columns", "各次測量", "columns", numeric_only=True, help="至少 3 欄。")])
def friedman(df, p):
    cols, X, note = _repeated(df, p)
    n, k = X.shape
    if not np.ptp(X, axis=1).any():
        raise AnalysisError("每個人各次的分數都一樣，無法檢定。")
    chi, pv = st.friedmanchisquare(*X.T)
    w = chi / (n * (k - 1))
    ranks = st.rankdata(X, axis=1).mean(axis=0)
    posthoc = []
    for i, j in combinations(range(k), 2):
        diff = X[:, i] - X[:, j]
        nzd = diff[diff != 0]
        q = float(st.wilcoxon(X[:, i], X[:, j]).pvalue) if len(nzd) else 1.0
        rk = st.rankdata(np.abs(nzd))
        posthoc.append({"a": cols[i], "b": cols[j], "direction": float((rk * np.sign(nzd)).sum()), "p": q})
    for x, q in zip(posthoc, _adjust([x["p"] for x in posthoc])):
        x["p"] = q
    text = (f"Friedman 檢定顯示，{k} 次測量間的差異{'達' if pv < .05 else '未達'}顯著，χ²({k - 1}, *N* = {n}) = {f2(chi)}，"
            f"{pt(pv)}，Kendall's *W* = {nz(w)}。")
    if pv < .05:
        sig = _sig_pairs(posthoc, "direction")
        text += f"Holm 校正之 Wilcoxon 事後比較顯示：{'；'.join(sig)}。" if sig else "校正後事後比較未發現顯著的兩兩差異。"
    tables = [_repeated_table(cols, X, note),
              table("Friedman 檢定", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1), ("w", "Kendall's W")],
                    [{"chi": f2(chi), "df": str(k - 1), "p": fp(pv), "w": nz(w)}],
                    "平均等級：" + "、".join(f"{c} {f2(r)}" for c, r in zip(cols, ranks)) + "。"),
              table("事後比較（Wilcoxon，Holm 校正）", [("pair", "比較"), ("p", "校正後 p")],
                    [{"pair": f"{x['a']} − {x['b']}", "p": fp(x["p"])} for x in posthoc])]
    return result(tables, [_line("各次測量平均等級", cols, {"mean_rank": ranks})], [], text,
                  {"chi2": chi, "df": k - 1, "p": pv, "w": w, "n": n, "posthoc": posthoc})


def _levels(s: pd.Series, name: str, most=10) -> tuple[np.ndarray, list[str]]:
    """回傳 (每列的類別文字, 依序排列的類別)。"""
    keys = sorted(s.unique(), key=lambda v: (str(type(v)), v))
    if not 2 <= len(keys) <= most:
        raise AnalysisError(f"「{name}」需有 2 至 {most} 類，目前 {len(keys)} 類；可先用「重新編碼」合併。")
    return s.map(label_of).to_numpy(), [label_of(k) for k in keys]


def _effect(codes: np.ndarray, levels: list[str]) -> np.ndarray:
    M = np.column_stack([(codes == v).astype(float) for v in levels[:-1]])
    M[codes == levels[-1]] = -1
    return M


def _pairs_on_means(levels, means, var_factor, mse, dfe) -> list[dict]:
    """邊際平均的兩兩比較（共同誤差項，Bonferroni）。var_factor：各平均數變異相對 MSE 的倍數。"""
    out = []
    for i, j in combinations(range(len(levels)), 2):
        md = means[i] - means[j]
        out.append({"a": levels[i], "b": levels[j], "mean_diff": md,
                    "p": float(2 * st.t.sf(abs(md) / np.sqrt(mse * (var_factor[i] + var_factor[j])), dfe))})
    for x, q in zip(out, _adjust([x["p"] for x in out], "bonferroni")):
        x["p"] = q
    return out


def _pair_rows(title, pairs):
    return table(title, [("pair", "比較"), ("md", "平均差"), ("p", "校正後 p")],
                 [{"pair": f"{x['a']} − {x['b']}", "md": f2(x["mean_diff"]), "p": fp(x["p"])} for x in pairs])


@register("two_way_anova", "二因子變異數分析", "比較", "兩個分組因子的主要效果與交互作用（型 III），含單純主要效果",
          [par("dv", "依變項", "column", numeric_only=True), par("factor_a", "因子 A", "column"), par("factor_b", "因子 B", "column")])
def two_way_anova(df, p):
    dv, fa, fb = p["dv"], p["factor_a"], p["factor_b"]
    if len({dv, fa, fb}) < 3:
        raise AnalysisError("依變項與兩個因子必須是三個不同的欄位。")
    d, note = complete(df, [dv, fa, fb], 6, varying=[dv])
    y = d[dv].to_numpy(float)
    ca, A = _levels(d[fa], fa)
    cb, B = _levels(d[fb], fb)
    cells = {(a, b): y[(ca == a) & (cb == b)] for a in A for b in B}
    empty = [f"{fa}={a} 且 {fb}={b}" for (a, b), x in cells.items() if len(x) < 2]
    if empty:
        raise AnalysisError(f"這些組合的人數不到 2 人：{'；'.join(empty[:6])}。二因子分析每一格都要有人，請合併類別。")
    one = np.ones((len(y), 1))
    Xa, Xb = _effect(ca, A), _effect(cb, B)
    Xab = np.column_stack([Xa[:, i] * Xb[:, j] for i in range(Xa.shape[1]) for j in range(Xb.shape[1])])
    terms = {"a": Xa, "b": Xb, "ab": Xab}

    def ssr(drop=None):
        X = np.column_stack([one] + [v for k, v in terms.items() if k != drop])
        e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
        return float(e @ e)

    sse, dfe = ssr(), len(y) - len(A) * len(B)
    if dfe <= 0 or sse <= 1e-10 * max(((y - y.mean()) ** 2).sum(), 1):
        raise AnalysisError("各組合內部沒有變異或人數不足，無法分析。")
    mse = sse / dfe
    effects, rows = {}, []
    for key, name in (("a", fa), ("b", fb), ("ab", f"{fa} × {fb}")):
        ss, df1 = ssr(key) - sse, terms[key].shape[1]
        F = ss / df1 / mse
        effects[key] = {"ss": ss, "df": df1, "F": F, "p": float(st.f.sf(F, df1, dfe)), "partial_eta2": ss / (ss + sse)}
        rows.append({"src": name, "ss": f2(ss), "df": str(df1), "ms": f2(ss / df1), "f": f2(F),
                     "p": fp(effects[key]["p"]), "es": nz(effects[key]["partial_eta2"])})
    rows.append({"src": "誤差", "ss": f2(sse), "df": str(dfe), "ms": f2(mse), "f": "", "p": "", "es": ""})
    M = np.array([[cells[a, b].mean() for b in B] for a in A])
    N = np.array([[len(cells[a, b]) for b in B] for a in A], float)
    desc = [{"a": a, "b": b, "n": str(len(cells[a, b])), "m": f2(cells[a, b].mean()), "sd": f2(cells[a, b].std(ddof=1))}
            for a in A for b in B]
    lw, lp = _levene([(f"{a}{b}", x) for (a, b), x in cells.items()])
    norm = normality(np.concatenate([x - x.mean() for x in cells.values()]))
    checks = [check("變異數同質性", "warn" if lp < .05 else "pass", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                    "各格離散程度不同，結果需保守解讀。" if lp < .05 else ""),
              check("殘差常態性", norm[0], norm[3], "" if norm[0] == "pass" else "殘差偏離常態，人數少時需保守解讀。")]
    tables = [table("細格描述統計", [("a", fa), ("b", fb), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1)], desc, note),
              table("二因子變異數分析摘要表", [("src", "來源"), ("ss", "SS", 1), ("df", "df", 1), ("ms", "MS", 1), ("f", "F", 1),
                                      ("p", "p", 1), ("es", "淨 η²")], rows, "型 III 平方和（effect coding）。")]
    inter = effects["ab"]["p"] < .05
    say = lambda k, name: (f"{name}{'達' if effects[k]['p'] < .05 else '未達'}顯著，*F*({effects[k]['df']}, {dfe}) = "
                           f"{f2(effects[k]['F'])}，{pt(effects[k]['p'])}，淨 η² = {nz(effects[k]['partial_eta2'])}")
    text = (f"以{fa}與{fb}進行{dv}之二因子變異數分析。{say('ab', '兩因子交互作用')}；{say('a', fa + '主要效果')}；"
            f"{say('b', fb + '主要效果')}。")
    simple, posthoc = [], {}
    if inter:
        for f_name, other, levels, others, m, n in ((fa, fb, A, B, M, N), (fb, fa, B, A, M.T, N.T)):
            found = []
            for j, o in enumerate(others):
                gm = (m[:, j] * n[:, j]).sum() / n[:, j].sum()
                ss = float((n[:, j] * (m[:, j] - gm) ** 2).sum())
                df1 = len(levels) - 1
                F = ss / df1 / mse
                found.append({"effect": f_name, "at": f"{other}={o}", "ss": ss, "df": df1, "F": F, "p": float(st.f.sf(F, df1, dfe)),
                              "means": {lv: m[i, j] for i, lv in enumerate(levels)}})
            for x, q in zip(found, _adjust([x["p"] for x in found], "bonferroni")):
                x["p_adj"] = q
            simple += found
        tables.append(table("單純主要效果", [("src", "效果"), ("ss", "SS", 1), ("df", "df", 1), ("f", "F", 1), ("p", "校正後 p")],
                            [{"src": f"{x['effect']}（在 {x['at']}）", "ss": f2(x["ss"]), "df": f"{x['df']}, {dfe}",
                              "f": f2(x["F"]), "p": fp(x["p_adj"])} for x in simple],
                            "誤差項採全體誤差均方；同一因子的各次檢定做 Bonferroni 校正。"))
        sig = [f"在{x['at']}時，{x['effect']}的差異顯著（{pt(x['p_adj'])}）" for x in simple if x["p_adj"] < .05]
        text += "因交互作用顯著，主要效果不宜單獨解讀。單純主要效果分析顯示：" + ("；".join(sig) if sig else "校正後均未達顯著") + "。"
    else:
        for key, name, levels, means, nn in (("a", fa, A, M.mean(axis=1), (1 / N).sum(axis=1) / len(B) ** 2),
                                             ("b", fb, B, M.mean(axis=0), (1 / N).sum(axis=0) / len(A) ** 2)):
            if len(levels) > 2 and effects[key]["p"] < .05:
                posthoc[name] = _pairs_on_means(levels, means, nn, mse, dfe)
                tables.append(_pair_rows(f"{name}事後比較（Bonferroni，未加權邊際平均）", posthoc[name]))
                sig = _sig_pairs(posthoc[name])
                text += f"{name}事後比較顯示：{'；'.join(sig) if sig else '沒有顯著的兩兩差異'}。"
    figure = _line(f"{dv}細格平均數", A, {b: M[:, j] for j, b in enumerate(B)})
    return result(tables, [figure], checks, text,
                  {"a": effects["a"], "b": effects["b"], "interaction": effects["ab"], "df_error": dfe, "mse": mse, "n": len(y),
                   "simple_effects": simple, "posthoc": posthoc})


@register("mixed_anova", "混合設計二因子變異數分析", "比較", "組間因子 × 重複測量時間，含交互作用與單純主要效果",
          [par("group", "組別（組間因子）", "column"),
           par("columns", "各次測量", "columns", numeric_only=True, help="依時間順序勾選，至少 2 欄（如前測、後測）。")])
def mixed_anova(df, p):
    group, cols = p["group"], p["columns"]
    if len(cols) < 2:
        raise AnalysisError("請至少選 2 個測量時間點。")
    if group in cols:
        raise AnalysisError("組別欄不可同時是測量欄。")
    d, note = complete(df, [group, *cols], 5, varying=[])
    lab, G = _levels(d[group], group)
    X = d[cols].to_numpy(float)
    N, k, g = len(X), len(cols), len(G)
    parts = [X[lab == name] for name in G]
    ns = np.array([len(x) for x in parts], float)
    if ns.min() < 2 or N - g < 2:
        raise AnalysisError("每一組至少要 2 人。")
    C = _contrasts(k)
    Zs = [x @ C.T for x in parts]
    zm = np.array([z.mean(axis=0) for z in Zs])
    E = sum((z - z.mean(axis=0)).T @ (z - z.mean(axis=0)) for z in Zs)
    subj = [x.mean(axis=1) for x in parts]
    sm_ = np.array([s.mean() for s in subj])
    ss_g = float(k * (ns * (sm_ - (ns @ sm_) / N) ** 2).sum())
    ss_eb = float(k * sum(((s - s.mean()) ** 2).sum() for s in subj))
    zu, zw = zm.mean(axis=0), ns @ zm / N
    ss_t = float(zu @ zu / ((1 / ns).sum() / g ** 2))  # 型 III：各組未加權平均
    ss_i = float((ns[:, None] * (zm - zw) ** 2).sum())
    ss_ew = float(np.trace(E))
    total = max(((X - X.mean()) ** 2).sum(), 1)
    if ss_eb <= 1e-10 * total or ss_ew <= 1e-10 * total:
        raise AnalysisError("誤差變異為零，無法檢定；請確認沒有重複選到同一份分數。")
    dfb, dfeb, dft = g - 1, N - g, k - 1
    Fg = ss_g / dfb / (ss_eb / dfeb)
    between = {"F": Fg, "df1": dfb, "df2": dfeb, "p": float(st.f.sf(Fg, dfb, dfeb)), "partial_eta2": ss_g / (ss_g + ss_eb)}
    sp = _sphericity(E, dfeb, N)
    time, rt = _within("時間", ss_t, dft, ss_ew, dft * dfeb, sp)
    inter, ri = _within(f"時間 × {group}", ss_i, dft * dfb, ss_ew, dft * dfeb, sp)
    M = np.array([x.mean(axis=0) for x in parts])
    checks = [_sph_check(sp)]
    lev = [_levene([(n_, x[:, i]) for n_, x in zip(G, parts)]) for i in range(k)]
    bad = any(q < .05 for _, q in lev)
    checks.append(check("變異數同質性", "warn" if bad else "pass",
                        "；".join(f"{c}：Levene *F* = {f2(w)}, {pt(q)}" for c, (w, q) in zip(cols, lev)),
                        "有時間點各組離散程度不同，結果需保守解讀。" if bad else ""))
    norm = normality(np.concatenate([(x - x.mean(axis=0)).ravel() for x in parts]))
    checks.append(check("殘差常態性", norm[0], norm[3], "" if norm[0] == "pass" else "殘差偏離常態，人數少時需保守解讀。"))
    say = lambda s, name: (f"{name}{'達' if s['p'] < .05 else '未達'}顯著，*F*({fdf(s['df1'])}, {fdf(s['df2'])}) = {f2(s['F'])}，"
                           f"{pt(s['p'])}，淨 η² = {nz(s['partial_eta2'])}")
    text = (f"混合設計二因子變異數分析顯示，{group} × 時間{say(inter, '交互作用')}；{say(between, group + '主要效果')}；"
            f"{say(time, '時間主要效果')}。")
    if inter["correction"] != "假設球形":
        text += f"受試者內效果採 {inter['correction']} 校正。"
    tables = [table("各組各時間描述統計", [("g", group), ("t", "時間"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1)],
                    [{"g": n_, "t": c, "n": str(len(x)), "m": f2(x[:, i].mean()), "sd": f2(x[:, i].std(ddof=1))}
                     for n_, x in zip(G, parts) for i, c in enumerate(cols)], note),
              table("受試者間效果", [("src", "來源"), ("ss", "SS", 1), ("df", "df", 1), ("ms", "MS", 1), ("f", "F", 1), ("p", "p", 1), ("es", "淨 η²")],
                    [{"src": group, "ss": f2(ss_g), "df": str(dfb), "ms": f2(ss_g / dfb), "f": f2(Fg), "p": fp(between["p"]), "es": nz(between["partial_eta2"])},
                     {"src": "誤差", "ss": f2(ss_eb), "df": str(dfeb), "ms": f2(ss_eb / dfeb), "f": "", "p": "", "es": ""}],
                    "型 III 平方和。"),
              table("受試者內效果", WITHIN_COLS,
                    rt + ri + [{"src": "誤差（時間）", "c": "", "ss": f2(ss_ew), "df": str(dft * dfeb), "f": "", "p": "", "es": ""}],
                    "型 III 平方和；各組人數不等時，時間主要效果比較的是各組未加權平均。"),
              _sph_table(sp)]
    simple, posthoc = [], []
    if inter["p"] < .05:
        at_time = []
        for i, c in enumerate(cols):
            F, q = st.f_oneway(*[x[:, i] for x in parts])
            at_time.append({"effect": group, "at": c, "F": float(F), "df1": dfb, "df2": dfeb, "p": float(q)})
        at_group = []
        for n_, x in zip(G, parts):
            ss, sse, Eg = _rm_core(x)
            eps = _epsilon(_sphericity(Eg, len(x) - 1, len(x)))[0]
            df1, df2 = dft * eps, dft * (len(x) - 1) * eps
            F = ss / dft / (sse / (dft * (len(x) - 1)))
            at_group.append({"effect": "時間", "at": f"{group}={n_}", "F": F, "df1": df1, "df2": df2, "p": float(st.f.sf(F, df1, df2))})
        for fam in (at_time, at_group):
            for x, q in zip(fam, _adjust([x["p"] for x in fam], "bonferroni")):
                x["p_adj"] = q
        simple = at_time + at_group
        tables.append(table("單純主要效果", [("src", "效果"), ("df", "df", 1), ("f", "F", 1), ("p", "校正後 p")],
                            [{"src": f"{x['effect']}（在 {x['at']}）", "df": f"{fdf(x['df1'])}, {fdf(x['df2'])}", "f": f2(x["F"]),
                              "p": fp(x["p_adj"])} for x in simple],
                            "組別效果以各時間點單因子變異數分析檢定；時間效果以各組重複量數分析檢定（必要時校正自由度）；各做 Bonferroni 校正。"))
        sig = [f"在{x['at']}時{x['effect']}的差異顯著（{pt(x['p_adj'])}）" for x in simple if x["p_adj"] < .05]
        text += "因交互作用顯著，主要效果不宜單獨解讀。單純主要效果分析顯示：" + ("；".join(sig) if sig else "校正後均未達顯著") + "。"
    elif g > 2 and between["p"] < .05:
        posthoc = _pairs_on_means(G, sm_, 1 / ns, ss_eb / dfeb / k, dfeb)
        tables.append(_pair_rows(f"{group}事後比較（Bonferroni）", posthoc))
        sig = _sig_pairs(posthoc)
        text += f"{group}事後比較顯示：{'；'.join(sig) if sig else '沒有顯著的兩兩差異'}。"
    return result(tables, [_line("各組各時間平均數", cols, {n_: M[i] for i, n_ in enumerate(G)})], checks, text,
                  {"group": between, "time": time, "interaction": inter, "epsilon_gg": sp["gg"], "epsilon_hf": sp["hf"],
                   "n": N, "simple_effects": simple, "posthoc": posthoc})


def _compare(parts):
    """一個背景 × 一個分數：2 類用 t、3 類以上用 ANOVA；變異不等改 Welch。"""
    xs = [x for _, x in parts]
    k, N = len(xs), sum(map(len, xs))
    if all(np.ptp(x) == 0 for x in xs):
        raise AnalysisError("各組內部都沒有變異，無法比較。")
    lp = _levene(parts)[1]
    welch = bool(np.isfinite(lp) and lp < .05 and all(np.ptp(x) > 0 for x in xs))
    allx = np.concatenate(xs)
    ssb = sum(len(x) * (x.mean() - allx.mean()) ** 2 for x in xs)
    msw = sum(((x - x.mean()) ** 2).sum() for x in xs) / (N - k)
    post = []
    if k == 2:
        a, b = xs
        r = st.ttest_ind(a, b, equal_var=not welch)
        va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
        nu = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1)) if welch else N - 2
        stat, pv, dof = float(r.statistic), float(r.pvalue), fdf(nu)
        method, es_name = ("Welch t" if welch else "t"), "d"
        es = (a.mean() - b.mean()) / np.sqrt(msw)
        if pv < .05:
            post = [f"{parts[0][0]}{'>' if stat > 0 else '<'}{parts[1][0]}"]
    else:
        if welch:
            r = anova_oneway(xs, use_var="unequal", welch_correction=True)
            stat, pv, dof = float(r.statistic), float(r.pvalue), f"{k - 1}, {f2(r.df_denom)}"
        else:
            stat, pv = map(float, st.f_oneway(*xs))
            dof = f"{k - 1}, {N - k}"
        method, es_name, es = ("Welch F" if welch else "F"), "η²", ssb / (ssb + msw * (N - k))
        if pv < .05:
            for (ga, a), (gb, b) in combinations(parts, 2):
                md = a.mean() - b.mean()
                if welch:
                    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
                    nu = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
                    q = st.studentized_range.sf(abs(md) / np.sqrt((va + vb) / 2), k, nu)
                else:
                    q = st.f.sf(md ** 2 / (msw * (1 / len(a) + 1 / len(b)) * (k - 1)), k - 1, N - k)
                if q < .05:
                    post.append(f"{ga}{'>' if md > 0 else '<'}{gb}")
    return {"method": method, "stat": stat, "df": dof, "p": pv, "es_name": es_name, "es": float(es), "posthoc": post,
            "welch": welch, "k": k}


@register("group_differences", "背景變項差異分析總表", "比較", "多個背景變項 × 多個分數，一次完成 t／ANOVA、效果量與事後比較",
          [par("dvs", "要比較的分數", "columns", numeric_only=True), par("factors", "背景變項", "columns")])
def group_differences(df, p):
    dvs, factors = p["dvs"], p["factors"]
    if set(dvs) & set(factors):
        raise AnalysisError("同一欄不可同時是分數與背景變項。")
    if len(dvs) * len(factors) > 100:
        raise AnalysisError("組合超過 100 個，請分批分析。")
    found, desc, figures = [], [], []
    for factor in factors:
        for dv in dvs:
            _, _, parts, _ = _groups(df, {"dv": dv, "group": factor})
            found.append({"factor": factor, "dv": dv, **_compare(parts)})
            desc += [{"f": factor, "g": g, "v": dv, "n": str(len(x)), "m": f2(x.mean()), "sd": f2(x.std(ddof=1))} for g, x in parts]
            figures.append({**_group_bar(dv, parts), "title": f"不同{factor}的{dv}平均數"})
    for x, q in zip(found, _adjust([x["p"] for x in found])):
        x["p_holm"] = q
    rows = [{"f": x["factor"], "v": x["dv"], "m": x["method"], "s": f2(x["stat"]), "df": x["df"], "p": fp(x["p"]),
             "h": fp(x["p_holm"]), "es": f"{x['es_name']} = {f2(x['es']) if x['es_name'] == 'd' else nz(x['es'])}",
             "post": "；".join(x["posthoc"]) or "—"} for x in found]
    sig = [x for x in found if x["p"] < .05]
    checks = [check("多重比較", "warn" if len(found) > 1 else "pass", f"一次做了 {len(found)} 個比較",
                    f"比較越多，越容易碰巧出現顯著；請一併參考 Holm 校正後 p（校正後仍顯著 {sum(x['p_holm'] < .05 for x in found)} 個）。"
                    if len(found) > 1 else "")]
    text = (f"以{'、'.join(factors)}為背景變項，檢視{'、'.join(dvs)}的差異。" + (
        "；".join(f"不同{x['factor']}在{x['dv']}上差異顯著（{x['method'].replace('t', '*t*').replace('F', '*F*')}({x['df']}) = "
                 f"{f2(x['stat'])}，{pt(x['p'])}" + (f"；{'、'.join(x['posthoc'])}" if x["posthoc"] else "") + "）" for x in sig) + "。其餘未達顯著。"
        if sig else "各項差異均未達顯著。"))
    return result(
        [table("背景變項差異分析總表", [("f", "背景變項"), ("v", "分數"), ("m", "方法"), ("s", "統計量"), ("df", "df", 1), ("p", "p", 1),
                                ("h", "Holm 校正 p"), ("es", "效果量"), ("post", "事後比較")], rows,
               "兩類用 t、三類以上用 F；Levene 顯著時改用 Welch。事後比較採 Scheffé，Welch 時採 Games–Howell。各比較依該兩欄的有效資料計算。"),
         table("各組描述統計", [("f", "背景變項"), ("g", "組別"), ("v", "分數"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1)], desc)],
        figures[:8], checks, text, {"rows": found})


@register("manova", "單因子多變量變異數分析", "比較", "多個依變項一起比組別差異；Wilks' Λ、Pillai、Box's M 與後續單變量",
          [par("dvs", "依變項（2 個以上）", "columns", numeric_only=True), par("group", "分組變項", "column")])
def manova(df, p):
    dvs, group = p["dvs"], p["group"]
    if len(dvs) < 2 or group in dvs:
        raise AnalysisError("請選至少 2 個依變項，且分組欄不可列為依變項。")
    d, note = complete(df, [group, *dvs], 6, varying=dvs)
    lab, G = _levels(d[group], group, 20)
    Y = d[dvs].to_numpy(float)
    N, m, g = len(Y), len(dvs), len(G)
    parts = [Y[lab == name] for name in G]
    small = [n for n, x in zip(G, parts) if len(x) <= m]
    if small:
        raise AnalysisError(f"組別「{'、'.join(small)}」人數需多於依變項數（{m}）。")
    covs = [np.cov(x, rowvar=False) for x in parts]
    E = sum(c * (len(x) - 1) for c, x in zip(covs, parts))
    H = sum(len(x) * np.outer(x.mean(0) - Y.mean(0), x.mean(0) - Y.mean(0)) for x in parts)
    if np.linalg.matrix_rank(E) < m:
        raise AnalysisError("依變項之間完全重複（例如同時選了總分與各分項），請移除重複的欄位。")
    dfh, dfe = g - 1, N - g
    logE, logT = np.linalg.slogdet(E)[1], np.linalg.slogdet(E + H)[1]
    wilks = float(np.exp(logE - logT))
    t = np.sqrt((m * m * dfh * dfh - 4) / (m * m + dfh * dfh - 5)) if m * m + dfh * dfh - 5 > 0 else 1.0
    w1, w2 = m * dfh, (dfe - (m - dfh + 1) / 2) * t - (m * dfh - 2) / 2
    lt = wilks ** (1 / t)
    Fw = (1 - lt) / lt * w2 / w1
    V = float(np.trace(np.linalg.solve(E + H, H)))
    s = min(m, dfh)
    a, b = (abs(m - dfh) - 1) / 2, (dfe - m - 1) / 2
    v1, v2 = s * (2 * a + s + 1), s * (2 * b + s + 1)
    Fv = (2 * b + s + 1) / (2 * a + s + 1) * V / (s - V)
    multi = {"wilks": {"value": wilks, "F": Fw, "df1": w1, "df2": w2, "p": float(st.f.sf(Fw, w1, w2))},
             "pillai": {"value": V, "F": Fv, "df1": v1, "df2": v2, "p": float(st.f.sf(Fv, v1, v2))}}
    M_ = dfe * logE - dfe * m * np.log(dfe) - sum((len(x) - 1) * np.linalg.slogdet(c)[1] for c, x in zip(covs, parts))
    c1 = (sum(1 / (len(x) - 1) for x in parts) - 1 / dfe) * (2 * m * m + 3 * m - 1) / (6 * (m + 1) * (g - 1))
    bdf = m * (m + 1) * (g - 1) // 2
    bp = float(st.chi2.sf(M_ * (1 - c1), bdf))
    box = check("共變數矩陣同質性", "warn" if bp < .001 else "pass", f"Box's *M* = {f2(M_)}, {pt(bp)}",
                "各組共變數矩陣不同，建議以 Pillai's Trace 為準。" if bp < .001 else "")
    main = multi["pillai" if bp < .001 else "wilks"]
    uni = []
    for i, dv in enumerate(dvs):
        ssh, sse = H[i, i], E[i, i]
        F = ssh / dfh / (sse / dfe)
        uni.append({"dv": dv, "F": F, "p": float(st.f.sf(F, dfh, dfe)), "partial_eta2": ssh / (ssh + sse), "ss": ssh, "sse": sse})
    crit = .05 / m
    sig = [x["dv"] for x in uni if x["p"] < crit]
    name = "Pillai's Trace" if bp < .001 else "Wilks' Λ"
    text = (f"單因子多變量變異數分析顯示，不同{group}在{'、'.join(dvs)}上的整體差異{'達' if main['p'] < .05 else '未達'}顯著，"
            f"{name} = {nz(main['value'], 3)}，*F*({fdf(main['df1'])}, {fdf(main['df2'])}) = {f2(main['F'])}，{pt(main['p'])}。")
    if main["p"] < .05:
        text += f"後續單變量分析（Bonferroni 調整 α = {nz(crit, 3)}）顯示，" + (f"{'、'.join(sig)}有顯著差異。" if sig else "個別依變項均未達調整後的顯著水準。")
    tables = [table("各組描述統計", [("g", group), ("v", "依變項"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1)],
                    [{"g": n, "v": dv, "n": str(len(x)), "m": f2(x[:, i].mean()), "sd": f2(x[:, i].std(ddof=1))}
                     for n, x in zip(G, parts) for i, dv in enumerate(dvs)], note),
              table("多變量檢定", [("t", "檢定"), ("v", "值"), ("f", "F", 1), ("df", "df", 1), ("p", "p", 1)],
                    [{"t": n, "v": nz(multi[k]["value"], 3), "f": f2(multi[k]["F"]),
                      "df": f"{fdf(multi[k]['df1'])}, {fdf(multi[k]['df2'])}", "p": fp(multi[k]["p"])}
                     for k, n in (("wilks", "Wilks' Λ"), ("pillai", "Pillai's Trace"))]),
              table("後續單變量變異數分析", [("v", "依變項"), ("ss", "SS", 1), ("sse", "誤差 SS"), ("df", "df", 1), ("f", "F", 1), ("p", "p", 1), ("es", "淨 η²")],
                    [{"v": x["dv"], "ss": f2(x["ss"]), "sse": f2(x["sse"]), "df": f"{dfh}, {dfe}", "f": f2(x["F"]), "p": fp(x["p"]),
                      "es": nz(x["partial_eta2"])} for x in uni], f"以 α = {nz(crit, 3)} 判斷顯著。Box's M 的 p 值採卡方近似。")]
    figure = {"type": "bar", "title": "各組平均數", "x": "name", "series": G,
              "data": [{"name": dv, **{n: x[:, i].mean() for n, x in zip(G, parts)}} for i, dv in enumerate(dvs)]}
    return result(tables, [figure], [box], text,
                  {**multi, "p": main["p"], "box_m": M_, "box_p": bp, "univariate": uni, "alpha_adjusted": crit, "n": N})


@register("logistic", "二元邏輯斯迴歸", "模型", "預測「有／沒有」這類兩種結果；勝算比、模型檢定與分類正確率",
          [par("dv", "依變項（只有兩類）", "column"),
           par("event", "要預測哪一類", "text", False, help="例如「有」或 1；留空時數字取較大者。"),
           par("predictors", "預測變項", "columns", help="文字欄會自動轉成虛擬變項；數字欄一律當連續分數。")])
def logistic(df, p):
    dv, preds = p["dv"], p["predictors"]
    if dv in preds:
        raise AnalysisError("依變項不可同時列為預測變項。")
    d, note = complete(df, [dv, *preds], len(preds) + 10)
    keys = sorted(d[dv].unique(), key=lambda v: (str(type(v)), v))
    if len(keys) != 2:
        raise AnalysisError(f"依變項「{dv}」要剛好兩類，目前 {len(keys)} 類；可先用「重新編碼」合併。")
    names = [label_of(k) for k in keys]
    event = str(p["event"]).strip() if p["event"] else next((n for n in names if n.lower() in ("是", "有", "通過", "yes")), names[1])
    if event not in names:
        raise AnalysisError(f"「要預測哪一類」只能填：{'、'.join(names)}。")
    other = names[1 - names.index(event)]
    y = (d[dv].map(label_of) == event).to_numpy(float)
    X, refs = {}, []
    for c in preds:
        if pd.api.types.is_numeric_dtype(d[c]):
            X[c] = d[c].to_numpy(float)
            continue
        codes, levels = _levels(d[c], c, 15)
        refs.append(f"{c} 以「{levels[0]}」為參照組")
        for lv in levels[1:]:
            X[f"{c}：{lv}（對 {levels[0]}）"] = (codes == lv).astype(float)
    X = pd.DataFrame(X, index=d.index)
    A = np.column_stack([np.ones(len(X)), X.to_numpy()])
    if np.linalg.matrix_rank(A) < A.shape[1]:
        raise AnalysisError("預測變項之間完全重複，請移除重複的欄位。")
    separated = AnalysisError("某個預測變項（或組合）幾乎可以完美分出兩類結果（完全分離），模型估不出來。"
                              "請檢查是否選到和依變項同一件事的欄位、某類別是否全部都是同一結果；可合併類別或移除該變項。")
    try:
        fit = sm.Logit(y, A).fit(disp=0, maxiter=100)
    except Exception as e:  # statsmodels 對分離情形丟出的例外型別依版本而異
        raise separated from e
    sd = np.r_[0, X.std().to_numpy()]
    if (not fit.mle_retvals["converged"] or not np.isfinite(fit.bse).all()
            or (np.abs(fit.params) * sd > 15).any() or (fit.bse * sd > 50).any()):
        raise separated
    terms = ["常數", *X.columns]
    co, rows = {}, []
    for i, name in enumerate(terms):
        b, se = fit.params[i], fit.bse[i]
        wald, pv = (b / se) ** 2, float(fit.pvalues[i])
        lo, hi = np.exp(b - 1.959964 * se), np.exp(b + 1.959964 * se)
        co[name] = {"b": b, "se": se, "wald": wald, "p": pv, "or": np.exp(b), "ci_low": lo, "ci_high": hi}
        rows.append({"v": name, "b": f2(b), "se": f2(se), "w": f2(wald), "p": fp(pv), "or": f2(np.exp(b)),
                     "ci": "—" if not i else f"[{f2(lo)}, {f2(hi)}]"})
    n = len(y)
    chi, k = float(2 * (fit.llf - fit.llnull)), len(X.columns)
    cs = 1 - np.exp(2 * (fit.llnull - fit.llf) / n)
    nk = float(cs / (1 - np.exp(2 * fit.llnull / n)))
    pred = (fit.predict(A) >= .5).astype(float)
    acc, base = float((pred == y).mean()), float(max(y.mean(), 1 - y.mean()))
    mp = float(st.chi2.sf(chi, k))
    cls = [{"v": name, "a": str(int(((y == v) & (pred == 0)).sum())), "b": str(int(((y == v) & (pred == 1)).sum())),
            "c": f2((pred[y == v] == v).mean() * 100) + "%"} for v, name in ((0, other), (1, event))]
    checks = [check("各類樣本數", "pass" if min(y.sum(), n - y.sum()) >= 10 * k else "warn",
                    f"較少的一類有 {int(min(y.sum(), n - y.sum()))} 人，預測項 {k} 個",
                    "" if min(y.sum(), n - y.sum()) >= 10 * k else "一般希望每個預測項有 10 人以上，請減少預測變項。")]
    if k > 1:
        checks.append(vif_check(vif_values(X)))
    sig = [f"{t}（OR = {f2(co[t]['or'])}，{pt(co[t]['p'])}）" for t in X.columns if co[t]["p"] < .05]
    text = (f"以二元邏輯斯迴歸預測{dv}為「{event}」的勝算。整體模型{'達' if mp < .05 else '未達'}顯著，χ²({k}, *N* = {n}) = {f2(chi)}，{pt(mp)}，"
            f"Nagelkerke *R*² = {nz(nk)}，分類正確率 {f2(acc * 100)}%（全部猜多數類時為 {f2(base * 100)}%）。"
            + (f"顯著的預測變項：{'；'.join(sig)}。" if sig else "各預測變項均未達顯著。"))
    tables = [table("邏輯斯迴歸係數", [("v", "變項"), ("b", "B", 1), ("se", "SE", 1), ("w", "Wald"), ("p", "p", 1), ("or", "OR"), ("ci", "OR 95% CI")], rows,
                    f"{note} 預測目標：{dv} = {event}。" + ("；".join(refs) + "。" if refs else "")),
              table("模型摘要", [("chi", "模型 χ²"), ("df", "df", 1), ("p", "p", 1), ("ll", "−2LL"), ("cs", "Cox & Snell R²"), ("nk", "Nagelkerke R²")],
                    [{"chi": f2(chi), "df": str(k), "p": fp(mp), "ll": f2(-2 * fit.llf), "cs": nz(cs), "nk": nz(nk)}]),
              table("分類表（切點 .5）", [("v", "實際＼預測"), ("a", other), ("b", event), ("c", "正確率")], cls, f"總正確率 {f2(acc * 100)}%。")]
    figure = {"type": "bar", "title": "勝算比 OR", "x": "name", "series": ["or"],
              "data": [{"name": t, "or": co[t]["or"]} for t in X.columns]}
    return result(tables, [figure], checks, text,
                  {"chi2": chi, "df": k, "p": mp, "nagelkerke": nk, "cox_snell": cs, "accuracy": acc, "baseline": base,
                   "event": event, "coefficients": co, "n": n})
