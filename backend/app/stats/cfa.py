"""驗證性因素分析（semopy，最大概似法）。"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

from .base import AnalysisError, check, complete, f2, fp, nz, par, pt, register, result, stars, table


@register("cfa", "驗證性因素分析", "量表", "適配指標、標準化負荷量、組合信度 CR 與 AVE",
          [par("factors", "構面與題項", "columns_group", numeric_only=True, help="{構面名: [題項欄位]}")])
def cfa(df, p):
    import semopy  # 連帶載入 sympy，較慢，用到才載

    factors = p["factors"]
    items = [c for cols in factors.values() for c in cols]
    if len(items) != len(set(items)):
        raise AnalysisError("每個題項只能屬於一個構面。")
    for name, cols in factors.items():
        need = 3 if len(factors) == 1 else 2
        if len(cols) < need:
            raise AnalysisError(f"構面「{name}」至少需要 {need} 個題項才能辨識模型。")
    d, note = complete(df, items, max(30, len(items) * 2))
    n = len(d)
    # 欄名改代號，避免中文或特殊字元干擾 semopy 語法
    alias = {c: f"x{i}" for i, c in enumerate(items)}
    fnames = list(factors)
    data = d.rename(columns=alias).astype(float)
    S = np.cov(data.to_numpy(), rowvar=False, bias=True)
    if np.linalg.eigvalsh(np.corrcoef(data.to_numpy(), rowvar=False)).min() < 1e-8:
        raise AnalysisError("題項之間完全共線，請移除重複題項或總分欄。")
    desc = "\n".join(f"F{i} =~ " + " + ".join(alias[c] for c in factors[f]) for i, f in enumerate(fnames))
    fail = "CFA 模型無法收斂。請檢查題項分組是否正確、反向題是否已反向計分，或增加樣本。"
    try:
        model = semopy.Model(desc)
        res = model.fit(data)
        if not res.success:
            raise AnalysisError(fail)
        est = model.inspect(std_est=True)
        fit = semopy.calc_stats(model).iloc[0]
        sigma = model.calc_sigma()[0]
    except AnalysisError:
        raise
    except Exception as e:  # semopy 內部例外型別不固定
        raise AnalysisError(fail) from e

    order = [data.columns.get_loc(v) for v in model.vars["observed"]]
    S = S[np.ix_(order, order)]
    sd = np.sqrt(np.diag(S))
    resid = (S - sigma) / np.outer(sd, sd)
    srmr = float(np.sqrt(np.mean(resid[np.tril_indices_from(resid)] ** 2)))
    dof, chi = float(fit["DoF"]), float(fit["chi2"])
    chi_p = float(fit["chi2 p-value"]) if dof > 0 else np.nan
    tli, rmsea = float(fit["TLI"]), float(fit["RMSEA"])
    # semopy 的 CFI 未截斷（可能 <0 或 >1），依 Bentler 定義重算
    chi_b, dof_b = float(fit["chi2 Baseline"]), float(fit["DoF Baseline"])
    denom = max(chi_b - dof_b, chi - dof, 0)
    cfi = 1 - max(chi - dof, 0) / denom if denom > 0 else 1.0

    std_col = "Est. Std"
    lat = [f"F{i}" for i in range(len(fnames))]
    meas = est[(est["op"] == "~") & est["rval"].isin(lat)]
    if not np.isfinite(meas[std_col].astype(float)).all():
        raise AnalysisError(fail)
    back = {v: k for k, v in alias.items()}
    rows, frows, stats_f, warn_load, heywood = [], [], {}, [], False
    nodes, edges = [], []
    for i, f in enumerate(fnames):
        sub = meas[meas["rval"] == f"F{i}"]
        lam = sub[std_col].astype(float).to_numpy()
        if lam.sum() < 0:
            lam = -lam
        theta = 1 - lam ** 2
        heywood = heywood or bool((theta < 0).any())
        cr = float(lam.sum() ** 2 / (lam.sum() ** 2 + np.clip(theta, 0, None).sum()))
        ave = float(np.mean(lam ** 2))
        nodes.append({"id": f"F{i}", "label": f})
        loadings = {}
        for (_, r), l in zip(sub.iterrows(), lam):
            item = back[r["lval"]]
            pv = pd.to_numeric(r["p-value"], errors="coerce")
            se = pd.to_numeric(r["Std. Err"], errors="coerce")
            rows.append({"f": f, "item": item, "b": f2(pd.to_numeric(r["Estimate"], errors="coerce")),
                         "se": f2(se), "beta": nz(l), "p": fp(pv) if np.isfinite(pv) else "—"})
            loadings[item] = l
            if abs(l) < .5:
                warn_load.append(item)
            nodes.append({"id": r["lval"], "label": item})
            edges.append({"from": f"F{i}", "to": r["lval"], "label": nz(l) + stars(pv)})
        frows.append({"f": f, "k": str(len(lam)), "cr": nz(cr), "ave": nz(ave)})
        stats_f[f] = {"cr": cr, "ave": ave, "loadings": loadings}
    corrs = []
    cov = est[(est["op"] == "~~") & est["lval"].isin(lat) & est["rval"].isin(lat) & (est["lval"] != est["rval"])]
    for _, r in cov.iterrows():
        a, b = fnames[int(r["lval"][1:])], fnames[int(r["rval"][1:])]
        rv = float(r[std_col])
        pv = pd.to_numeric(r["p-value"], errors="coerce")
        corrs.append({"a": a, "b": b, "r": rv, "p": pv})
        edges.append({"from": r["lval"], "to": r["rval"], "label": nz(rv) + stars(pv)})

    def judge(name, value, ok, mid, detail):
        status = "pass" if ok else "warn" if mid else "fail"
        return check(name, status, detail, "" if ok else "檢視低負荷題項與修正指標，並以理論為依據修改模型。")

    if dof > 0:
        checks = [judge("CFI", cfi, cfi >= .95, cfi >= .90, f"CFI = {nz(cfi, 3)}"),
                  judge("TLI", tli, tli >= .95, tli >= .90, f"TLI = {nz(tli, 3)}"),
                  judge("RMSEA", rmsea, rmsea <= .06, rmsea <= .08, f"RMSEA = {nz(rmsea, 3)}"),
                  judge("SRMR", srmr, srmr <= .08, srmr <= .10, f"SRMR = {nz(srmr, 3)}")]
    else:
        checks = [check("模型適配", "warn", "模型恰好辨識（df = 0），適配指標無法評鑑模型好壞")]
    if st.chi2.sf(chi_b, dof_b) >= .05:
        checks.append(check("題項間相關", "fail", "基線模型未被拒絕，題項彼此幾乎無相關", "適配指標在此情況下沒有意義，請檢查題項分組與資料。"))
    if warn_load:
        checks.append(check("因素負荷量", "warn", f"{'、'.join(warn_load)} 標準化負荷量低於 .50", "確認反向題已反向計分或考慮刪題。"))
    if heywood:
        checks.append(check("Heywood case", "fail", "出現超過 1 的標準化負荷量（負的誤差變異）", "模型可能設定不當或樣本不足。"))
    if n < 200:
        checks.append(check("樣本量", "warn", f"N = {n}", "CFA 一般建議至少 200 筆。"))
    good = dof > 0 and st.chi2.sf(chi_b, dof_b) < .05 and cfi >= .90 and rmsea <= .08 and srmr <= .08
    verdict = "模型恰好辨識，無法以適配指標評鑑" if dof == 0 else "整體適配可接受" if good else "整體適配未達一般建議標準"
    chi_text = f"χ²({int(dof)}) = {f2(chi)}，{pt(chi_p)}，" if dof > 0 else ""
    text = (f"驗證性因素分析（{len(fnames)} 個構面、{len(items)} 題，*N* = {n}）結果：{chi_text}CFI = {nz(cfi, 3)}，TLI = {nz(tli, 3)}，"
            f"RMSEA = {nz(rmsea, 3)}，SRMR = {nz(srmr, 3)}，{verdict}。"
            + "；".join(f"{f} CR = {nz(v['cr'])}、AVE = {nz(v['ave'])}" for f, v in stats_f.items()) + "。")
    tables = [
        table("模型適配指標", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1), ("cfi", "CFI"), ("tli", "TLI"), ("rmsea", "RMSEA"), ("srmr", "SRMR")],
              [{"chi": f2(chi), "df": str(int(dof)), "p": fp(chi_p), "cfi": nz(cfi, 3), "tli": nz(tli, 3), "rmsea": nz(rmsea, 3), "srmr": nz(srmr, 3)}],
              note + " 最大概似估計。"),
        table("因素負荷量", [("f", "構面"), ("item", "題項"), ("b", "B", 1), ("se", "SE", 1), ("beta", "標準化 λ"), ("p", "p", 1)], rows,
              "各構面第一題固定為 1，故無 *SE* 與 *p*。"),
        table("組合信度與平均變異抽取量", [("f", "構面"), ("k", "題數"), ("cr", "CR"), ("ave", "AVE")], frows)]
    if corrs:
        tables.append(table("構面相關", [("pair", "構面"), ("r", "r", 1), ("p", "p", 1)],
                            [{"pair": f"{c['a']} – {c['b']}", "r": nz(c["r"]), "p": fp(c["p"])} for c in corrs]))
    return result(tables, [{"type": "path", "title": "CFA 路徑圖", "nodes": nodes, "edges": edges}], checks, text,
                  {"n": n, "chi2": chi, "df": dof, "p": chi_p, "cfi": cfi, "tli": tli, "rmsea": rmsea, "srmr": srmr,
                   "factors": stats_f, "factor_correlations": corrs})
