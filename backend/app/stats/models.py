"""迴歸、階層迴歸、中介、調節、多層次模型。"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.stattools import durbin_watson

from .base import AnalysisError, alt, check, complete, f2, fp, nz, par, pt, register, result, stars, table
from .descriptive import normality, vif_check, vif_values

COEF_COLS = [("term", "預測變項"), ("b", "B", 1), ("se", "SE", 1), ("beta", "β"), ("t", "t", 1), ("p", "p", 1), ("ci", "95% CI")]


def _ols(y: pd.Series, X: pd.DataFrame):
    A = sm.add_constant(X, has_constant="add")
    if np.linalg.matrix_rank(A.to_numpy(float)) < A.shape[1]:
        raise AnalysisError("預測變項之間完全共線（例如同時放入分量表與總分），請移除重複變項。")
    if len(y) <= A.shape[1] + 1:
        raise AnalysisError(f"樣本數（{len(y)}）不足以估計 {X.shape[1]} 個預測變項。")
    fit = sm.OLS(y.astype(float), A.astype(float)).fit()
    if fit.ssr <= 1e-10 * max(fit.centered_tss, 1):
        raise AnalysisError("預測變項可完全解釋依變項（殘差為零），請確認沒有把依變項的組成分數放入預測變項。")
    return fit


def _coef_rows(fit, y: pd.Series, X: pd.DataFrame, names: dict | None = None):
    ci = fit.conf_int()
    rows, stats = [], {}
    for term in fit.params.index:
        beta = np.nan if term == "const" else fit.params[term] * X[term].std(ddof=1) / y.std(ddof=1)
        label = "常數" if term == "const" else (names or {}).get(term, term)
        rows.append({"term": label, "b": f2(fit.params[term]), "se": f2(fit.bse[term]),
                     "beta": "—" if term == "const" else nz(beta), "t": f2(fit.tvalues[term]), "p": fp(fit.pvalues[term]),
                     "ci": f"[{f2(ci.loc[term, 0])}, {f2(ci.loc[term, 1])}]"})
        stats[label] = {"b": fit.params[term], "se": fit.bse[term], "beta": beta, "t": fit.tvalues[term],
                        "p": fit.pvalues[term], "ci_low": ci.loc[term, 0], "ci_high": ci.loc[term, 1]}
    return rows, stats


def _residual_checks(fit, X: pd.DataFrame) -> list[dict]:
    resid = np.asarray(fit.resid)
    status, _, _, detail = normality(resid)
    checks = [check("殘差常態性", status, detail, "" if status == "pass" else "樣本小時請留意推論；可考慮轉換依變項或以 bootstrap 信賴區間佐證。")]
    bp_p = float(het_breuschpagan(resid, fit.model.exog)[1])
    checks.append(check("殘差變異同質性（Breusch–Pagan）", "pass" if not bp_p < .05 else "warn", pt(bp_p),
                        "" if not bp_p < .05 else "殘差異質，建議報告穩健標準誤（HC3）或改用加權迴歸。"))
    if X.shape[1] > 1:
        checks.append(vif_check(vif_values(X)))
    dw = float(durbin_watson(resid))
    checks.append(check("殘差獨立性（Durbin–Watson）", "pass" if 1.5 <= dw <= 2.5 else "warn", f"DW = {f2(dw)}",
                        "" if 1.5 <= dw <= 2.5 else "殘差可能不獨立；若資料巢套於學校或班級，請改用多層次模型。"))
    out = int((np.abs(fit.get_influence().resid_studentized_internal) > 2.5).sum())
    if out:
        checks.append(check("離群值", "warn", f"{out} 筆標準化殘差 |z| > 2.5", "檢查這些個案是否為登錄錯誤或矛盾案例。"))
    return checks


def _scatter_resid(fit):
    return {"type": "scatter", "title": "殘差對預測值", "xLabel": "預測值", "yLabel": "殘差",
            "data": [{"x": a, "y": b} for a, b in zip(fit.fittedvalues[:500], fit.resid[:500])],
            "line": [{"x": fit.fittedvalues.min(), "y": 0}, {"x": fit.fittedvalues.max(), "y": 0}]}


def _predictor_text(stats: dict, names) -> str:
    parts = []
    for n in names:
        s = stats[n]
        v = (f"能顯著{'正向' if s['b'] > 0 else '負向'}預測依變項" if s["p"] < .05 else "之預測效果未達顯著")
        parts.append(f"{n}{v}（*B* = {f2(s['b'])}，β = {nz(s['beta'])}，{pt(s['p'])}）")
    return "；".join(parts)


def _no_dv(dv, others):
    if dv in others:
        raise AnalysisError("依變項不可同時列為預測變項。")


@register("regression", "多元迴歸", "模型", "係數、標準化 β、VIF 與殘差診斷",
          [par("dv", "依變項", "column", numeric_only=True), par("predictors", "預測變項", "columns", numeric_only=True)])
def regression(df, p):
    dv, preds = p["dv"], p["predictors"]
    _no_dv(dv, preds)
    d, note = complete(df, [dv] + preds, len(preds) + 3)
    y, X = d[dv], d[preds]
    fit = _ols(y, X)
    rows, stats = _coef_rows(fit, y, X)
    f_p = float(fit.f_pvalue)
    text = (f"以{'、'.join(preds)}預測{dv}之迴歸模型{'達' if f_p < .05 else '未達'}顯著，"
            f"*F*({int(fit.df_model)}, {int(fit.df_resid)}) = {f2(fit.fvalue)}，{pt(f_p)}，*R*² = {nz(fit.rsquared)}，"
            f"調整後 *R*² = {nz(fit.rsquared_adj)}。個別預測變項中，{_predictor_text(stats, preds)}。")
    return result(
        [table(f"預測{dv}之多元迴歸分析", COEF_COLS, rows,
               f"{note} *R*² = {nz(fit.rsquared)}，調整後 *R*² = {nz(fit.rsquared_adj)}，"
               f"*F*({int(fit.df_model)}, {int(fit.df_resid)}) = {f2(fit.fvalue)}，{pt(f_p)}。")],
        [_scatter_resid(fit)], _residual_checks(fit, X), text,
        {"n": len(d), "r2": fit.rsquared, "adj_r2": fit.rsquared_adj, "F": fit.fvalue, "df_model": fit.df_model,
         "df_resid": fit.df_resid, "p": f_p, "coefficients": stats})


@register("hierarchical_regression", "階層迴歸", "模型", "分步投入預測變項，檢定 ΔR²",
          [par("dv", "依變項", "column", numeric_only=True),
           par("blocks", "投入步驟", "columns_group", numeric_only=True, help="依順序分組，例如 {\"控制變項\": [\"years\"]}。")])
def hierarchical_regression(df, p):
    dv, blocks = p["dv"], p["blocks"]
    allp = [c for cols in blocks.values() for c in cols]
    if len(allp) != len(set(allp)):
        raise AnalysisError("同一變項不可出現在多個步驟。")
    _no_dv(dv, allp)
    d, note = complete(df, [dv] + allp, len(allp) + 3)
    y = d[dv]
    used, prev, summary, coef_rows, steps = [], None, [], [], []
    fit = None
    for i, (name, cols) in enumerate(blocks.items(), 1):
        used += cols
        fit = _ols(y, d[used])
        if prev is None:
            dr2, df1 = fit.rsquared, fit.df_model
            fchg, pchg = float(fit.fvalue), float(fit.f_pvalue)
        else:
            dr2 = fit.rsquared - prev.rsquared
            fchg, pchg, df1 = fit.compare_f_test(prev)
        summary.append({"step": f"{i}. {name}", "r2": nz(fit.rsquared), "adj": nz(fit.rsquared_adj), "dr2": nz(dr2),
                        "f": f2(fchg), "df": f"{int(df1)}, {int(fit.df_resid)}", "p": fp(pchg)})
        rows, stats = _coef_rows(fit, y, d[used])
        coef_rows += [{**r, "term": f"步驟{i}｜{r['term']}"} for r in rows]
        steps.append({"name": name, "predictors": cols, "r2": fit.rsquared, "delta_r2": dr2, "F_change": fchg,
                      "p_change": pchg, "coefficients": stats})
        prev = fit
    parts = [f"步驟{i}（{s['name']}）Δ*R*² = {nz(s['delta_r2'])}，Δ*F* = {f2(s['F_change'])}，{pt(s['p_change'])}，"
             f"增量{'顯著' if s['p_change'] < .05 else '未達顯著'}" for i, s in enumerate(steps, 1)]
    text = (f"以{dv}為依變項進行階層迴歸。" + "；".join(parts) + f"。最終模型 *R*² = {nz(fit.rsquared)}。"
            f"最終模型中，{_predictor_text(steps[-1]['coefficients'], allp)}。")
    return result(
        [table("模型摘要", [("step", "步驟"), ("r2", "R²"), ("adj", "調整後 R²"), ("dr2", "ΔR²"), ("f", "ΔF"), ("df", "df"), ("p", "p", 1)], summary, note),
         table("各步驟係數", COEF_COLS, coef_rows, note)],
        [{"type": "bar", "title": "各步驟 R²", "x": "name", "series": ["r2"],
          "data": [{"name": s["name"], "r2": s["r2"]} for s in steps]}, _scatter_resid(fit)],
        _residual_checks(fit, d[used]), text, {"n": len(d), "r2": fit.rsquared, "steps": steps})


@register("mediation", "中介分析", "模型", "簡單中介，間接效果以百分位 bootstrap 信賴區間檢定",
          [par("x", "自變項 X", "column", numeric_only=True), par("m", "中介變項 M", "column", numeric_only=True),
           par("y", "依變項 Y", "column", numeric_only=True),
           par("covariates", "控制變項", "columns", False, numeric_only=True),
           par("n_boot", "Bootstrap 次數", "number", False, 5000, help="100–20000。"),
           par("seed", "亂數種子", "number", False, 42)])
def mediation(df, p):
    x, m, y, cov = p["x"], p["m"], p["y"], p["covariates"] or []
    if len({x, m, y}) < 3 or set(cov) & {x, m, y}:
        raise AnalysisError("X、M、Y 與控制變項必須是不同欄位。")
    B = int(p["n_boot"])
    if not 100 <= B <= 20000:
        raise AnalysisError("Bootstrap 次數需介於 100 與 20000。")
    d, note = complete(df, [x, m, y] + cov, max(10, len(cov) + 6))
    fa = _ols(d[m], d[[x] + cov])
    fb = _ols(d[y], d[[x, m] + cov])
    fc = _ols(d[y], d[[x] + cov])
    a, b, cp, c = fa.params[x], fb.params[m], fb.params[x], fc.params[x]
    ab = a * b
    Xa = np.column_stack([np.ones(len(d)), d[[x] + cov].to_numpy(float)])
    Xb = np.column_stack([np.ones(len(d)), d[[x, m] + cov].to_numpy(float)])
    mv, yv = d[m].to_numpy(float), d[y].to_numpy(float)
    rng = np.random.default_rng(int(p["seed"]))
    boots = np.empty(B)
    for i in range(B):
        s = rng.integers(0, len(d), len(d))
        boots[i] = (np.linalg.lstsq(Xa[s], mv[s], rcond=None)[0][1] *
                    np.linalg.lstsq(Xb[s], yv[s], rcond=None)[0][2])
    lo, hi = np.percentile(boots, [2.5, 97.5])
    sig = bool(lo > 0 or hi < 0)
    paths = [("a（X→M）", fa, x), ("b（M→Y）", fb, m), ("c′（直接效果）", fb, x), ("c（總效果）", fc, x)]
    rows = []
    for label, fit, term in paths:
        ci = fit.conf_int().loc[term]
        rows.append({"path": label, "b": f2(fit.params[term]), "se": f2(fit.bse[term]), "t": f2(fit.tvalues[term]),
                     "p": fp(fit.pvalues[term]), "ci": f"[{f2(ci[0])}, {f2(ci[1])}]"})
    rows.append({"path": "a×b（間接效果）", "b": f2(ab), "se": f2(boots.std(ddof=1)), "t": "", "p": "",
                 "ci": f"[{f2(lo)}, {f2(hi)}]"})
    std = lambda coef, u, v: coef * d[u].std() / d[v].std()
    edge = lambda f, t, coef, u, v, pv: {"from": f, "to": t, "label": nz(std(coef, u, v)) + stars(pv)}
    figure = {"type": "path", "title": "中介模型（標準化係數）",
              "nodes": [{"id": "X", "label": x}, {"id": "M", "label": m}, {"id": "Y", "label": y}],
              "edges": [edge("X", "M", a, x, m, fa.pvalues[x]), edge("M", "Y", b, m, y, fb.pvalues[m]),
                        edge("X", "Y", cp, x, y, fb.pvalues[x])]}
    direct_sig = fb.pvalues[x] < .05
    text = (f"以 {B} 次百分位 bootstrap 檢定「{m}」在「{x}」與「{y}」之間的中介效果。路徑 a：*B* = {f2(a)}，{pt(fa.pvalues[x])}；"
            f"路徑 b：*B* = {f2(b)}，{pt(fb.pvalues[m])}。間接效果 = {f2(ab)}，95% CI [{f2(lo)}, {f2(hi)}]，"
            f"信賴區間{'不含 0，間接效果顯著' if sig else '包含 0，間接效果未達顯著'}。"
            f"直接效果 *B* = {f2(cp)}，{pt(fb.pvalues[x])}（{'仍顯著' if direct_sig else '未達顯著'}）；總效果 *B* = {f2(c)}，{pt(fc.pvalues[x])}。"
            "以上為統計上的間接關聯，非實驗或縱貫設計時不宜作因果推論。")
    return result(
        [table("中介效果分析", [("path", "路徑"), ("b", "B", 1), ("se", "SE", 1), ("t", "t", 1), ("p", "p", 1), ("ci", "95% CI")], rows,
               f"{note} 間接效果之 *SE* 與 CI 由 bootstrap（{B} 次，seed = {int(p['seed'])}）估計。"
               + (f" 控制變項：{'、'.join(cov)}。" if cov else ""))],
        [figure], _residual_checks(fb, d[[x, m] + cov]), text,
        {"a": a, "b": b, "c": c, "c_prime": cp, "indirect": ab, "ci_low": lo, "ci_high": hi, "significant": sig,
         "n": len(d), "n_boot": B})


@register("moderation", "調節分析", "模型", "中心化交互作用與簡單斜率",
          [par("x", "自變項 X", "column", numeric_only=True), par("w", "調節變項 W", "column", numeric_only=True),
           par("y", "依變項 Y", "column", numeric_only=True),
           par("covariates", "控制變項", "columns", False, numeric_only=True)])
def moderation(df, p):
    x, w, y, cov = p["x"], p["w"], p["y"], p["covariates"] or []
    if len({x, w, y}) < 3 or set(cov) & {x, w, y}:
        raise AnalysisError("X、W、Y 與控制變項必須是不同欄位。")
    d, note = complete(df, [x, w, y] + cov, len(cov) + 8)
    Xc = pd.DataFrame({x: d[x] - d[x].mean(), w: d[w] - d[w].mean()}, index=d.index)
    Xc["__int"] = Xc[x] * Xc[w]
    for c in cov:
        Xc[c] = d[c]
    base = _ols(d[y], Xc.drop(columns="__int"))
    fit = _ols(d[y], Xc)
    iname = f"{x} × {w}"
    rows, stats = _coef_rows(fit, d[y], Xc, {"__int": iname})
    dr2 = fit.rsquared - base.rsquared
    fchg, pchg, _ = fit.compare_f_test(base)
    if d[w].nunique() == 2:
        levels = [(f"{w} = {v:g}", v - d[w].mean()) for v in sorted(d[w].unique())]
    else:
        sd = d[w].std()
        levels = [("低（−1 SD）", -sd), ("平均", 0.0), ("高（+1 SD）", sd)]
    V = fit.cov_params()
    slopes = []
    for label, v in levels:
        slope = fit.params[x] + fit.params["__int"] * v
        se = np.sqrt(V.loc[x, x] + v * v * V.loc["__int", "__int"] + 2 * v * V.loc[x, "__int"])
        t = slope / se
        slopes.append({"level": label, "w_centered": v, "slope": slope, "se": se, "t": t,
                       "p": float(2 * __import__("scipy.stats").stats.t.sf(abs(t), fit.df_resid))})
    xs = d[x].std()
    cov_part = sum(fit.params[c] * d[c].mean() for c in cov)
    pred = lambda xc, wc: fit.params["const"] + fit.params[x] * xc + fit.params[w] * wc + fit.params["__int"] * xc * wc + cov_part
    figure = {"type": "line", "title": "簡單斜率圖", "x": x, "series": [l for l, _ in levels],
              "data": [{x: name, **{l: pred(xc, v) for l, v in levels}} for name, xc in (("低（−1 SD）", -xs), ("高（+1 SD）", xs))]}
    ip = stats[iname]["p"]
    text = (f"將「{x}」與「{w}」中心化後檢定交互作用。交互作用項{'顯著' if ip < .05 else '未達顯著'}，*B* = {f2(stats[iname]['b'])}，"
            f"{pt(ip)}，Δ*R*² = {nz(dr2)}，「{w}」{'調節' if ip < .05 else '並未顯著調節'}「{x}」與「{y}」之關聯。")
    if ip < .05:
        text += "簡單斜率分析：" + "；".join(f"{s['level']}時 *B* = {f2(s['slope'])}，{pt(s['p'])}" for s in slopes) + "。"
    return result(
        [table("調節效果迴歸分析", COEF_COLS, rows,
               f"{note} X 與 W 已中心化；*R*² = {nz(fit.rsquared)}，交互作用 Δ*R*² = {nz(dr2)}，Δ*F* = {f2(fchg)}，{pt(pchg)}。"),
         table("簡單斜率", [("level", "調節變項水準"), ("b", "B", 1), ("se", "SE", 1), ("t", "t", 1), ("p", "p", 1)],
               [{"level": s["level"], "b": f2(s["slope"]), "se": f2(s["se"]), "t": f2(s["t"]), "p": fp(s["p"])} for s in slopes])],
        [figure], _residual_checks(fit, Xc), text,
        {"n": len(d), "r2": fit.rsquared, "delta_r2": dr2, "F_change": fchg, "interaction_p": ip,
         "coefficients": stats, "simple_slopes": slopes})


def _mixed(y, X, groups):
    """隨機截距模型。L-BFGS／BFGS 會謊報收斂並停在錯誤解，所以改用不受此影響的方法各跑一次，取概似值最高者。"""
    best = None
    for method in ("powell", "cg", "nm"):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fit = sm.MixedLM(y, X, groups=groups).fit(reml=True, method=method)
        except (np.linalg.LinAlgError, ValueError):
            continue
        if fit.converged and np.isfinite(fit.llf) and np.isfinite(fit.bse_fe).all() and (best is None or fit.llf > best.llf + 1e-6):
            best = fit
    if best is None:
        raise AnalysisError("多層次模型無法收斂，請檢查群組人數或減少預測變項。")
    return best


@register("multilevel", "多層次模型", "模型", "隨機截距模型與組內相關係數 ICC",
          [par("dv", "依變項", "column", numeric_only=True), par("cluster", "群組變項（如學校）", "column"),
           par("predictors", "固定效果預測變項", "columns", False, numeric_only=True)])
def multilevel(df, p):
    dv, cl, preds = p["dv"], p["cluster"], p["predictors"] or []
    if cl == dv or cl in preds:
        raise AnalysisError("群組變項不可同時作為依變項或預測變項。")
    _no_dv(dv, preds)
    d, note = complete(df, [dv, cl] + preds, len(preds) + 10, varying=[dv] + preds)
    g = d[cl].astype(str).to_numpy()
    sizes = pd.Series(g).value_counts()
    if len(sizes) < 3:
        raise AnalysisError("多層次模型至少需要 3 個群組。")
    if len(sizes) == len(d):
        raise AnalysisError("每個群組只有 1 筆資料，無法分離組間與組內變異。")
    y = d[dv].astype(float)
    null = _mixed(y, pd.DataFrame({"const": 1.0}, index=d.index), g)
    tau0, s0 = float(np.asarray(null.cov_re)[0, 0]), float(null.scale)
    icc = tau0 / (tau0 + s0)
    X = sm.add_constant(d[preds].astype(float), has_constant="add") if preds else pd.DataFrame({"const": 1.0}, index=d.index)
    if preds:
        _ols(y, d[preds])
    fit = _mixed(y, X, g) if preds else null
    tau, s2 = float(np.asarray(fit.cov_re)[0, 0]), float(fit.scale)
    ci = fit.conf_int()
    rows, coefs = [], {}
    for term in X.columns:
        name = "截距" if term == "const" else term
        rows.append({"term": name, "b": f2(fit.fe_params[term]), "se": f2(fit.bse_fe[term]), "z": f2(fit.tvalues[term]),
                     "p": fp(fit.pvalues[term]), "ci": f"[{f2(ci.loc[term, 0])}, {f2(ci.loc[term, 1])}]"})
        coefs[name] = {"b": fit.fe_params[term], "se": fit.bse_fe[term], "p": fit.pvalues[term]}
    deff = 1 + (sizes.mean() - 1) * icc
    checks = [check("群組數", "pass" if len(sizes) >= 30 else "warn", f"{len(sizes)} 個群組，平均每組 {f2(sizes.mean())} 人",
                    "" if len(sizes) >= 30 else "群組數少於 30，組間變異與標準誤估計可能偏誤，請保守解讀。"),
              check("組內相關（ICC）", "pass", f"ICC = {nz(icc, 3)}，設計效果 = {f2(deff)}",
                    "" if deff >= 2 or icc >= .05 else "群聚程度低，一般迴歸結果可能相近。")]
    status, _, _, detail = normality(np.asarray(fit.resid))
    checks.append(check("第一層殘差常態性", status, detail))
    text = (f"以{cl}為第二層單位（{len(sizes)} 組，*N* = {len(d)}）建立隨機截距模型。零模型 ICC = {nz(icc, 3)}，"
            f"表示{dv}總變異中約 {f2(icc * 100)}% 來自{cl}之間。")
    if preds:
        text += "固定效果中，" + "；".join(
            f"{n}與{dv}之關聯{'顯著' if coefs[n]['p'] < .05 else '未達顯著'}（*B* = {f2(coefs[n]['b'])}，{pt(coefs[n]['p'])}）" for n in preds) + "。"
    return result(
        [table("固定效果", [("term", "參數"), ("b", "B", 1), ("se", "SE", 1), ("z", "z", 1), ("p", "p", 1), ("ci", "95% CI")], rows, note),
         table("隨機效果", [("m", "模型"), ("tau", "組間變異 τ₀₀"), ("s", "組內變異 σ²"), ("icc", "ICC")],
               [{"m": "零模型", "tau": f2(tau0, 3), "s": f2(s0, 3), "icc": nz(icc, 3)}]
               + ([{"m": "預測模型", "tau": f2(tau, 3), "s": f2(s2, 3), "icc": nz(tau / (tau + s2), 3)}] if preds else []),
               "以 REML 估計。")],
        [{"type": "bar", "title": f"各{cl}之{dv}平均", "x": "name", "series": ["mean"],
          "data": [{"name": str(k), "mean": v} for k, v in y.groupby(g).mean().items()][:50]}],
        checks, text,
        {"icc": icc, "tau00": tau0, "sigma2": s0, "n": len(d), "n_groups": len(sizes), "design_effect": deff,
         "model_tau00": tau, "model_sigma2": s2, "coefficients": coefs})
