"""驗證性因素分析（semopy，最大概似法）。"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

from .base import AnalysisError, check, complete, f2, fp, nz, par, pt, register, result, stars, table


def prepare(df, groups: dict[str, list[str]], word: str, need: int):
    """檢查分組並改用代號欄名（避免中文或特殊字元干擾 semopy 語法）。回傳 (資料, 代號表, 測量模式語法, 註記)。"""
    items = [c for cols in groups.values() for c in cols]
    kind = "題項" if word == "構面" else "指標"
    if len(items) != len(set(items)):
        raise AnalysisError(f"每個{kind}只能屬於一個{word}。")
    for name, cols in groups.items():
        if len(cols) < need:
            raise AnalysisError(f"{word}「{name}」至少需要 {need} 個{kind}才能辨識模型。")
    d, note = complete(df, items, max(30, len(items) * 2))
    alias = {c: f"x{i}" for i, c in enumerate(items)}
    data = d.rename(columns=alias).astype(float)
    if np.linalg.eigvalsh(np.corrcoef(data.to_numpy(), rowvar=False)).min() < 1e-8:
        raise AnalysisError(f"{kind}之間完全共線，請移除重複{kind}或總分欄。")
    desc = "\n".join(f"F{i} =~ " + " + ".join(alias[c] for c in cols) for i, cols in enumerate(groups.values()))
    return data, alias, desc, note


def estimate(desc: str, data: pd.DataFrame, fail: str) -> dict:
    """估計模型並計算適配指標。"""
    import semopy  # 連帶載入 sympy，較慢，用到才載

    S = np.cov(data.to_numpy(), rowvar=False, bias=True)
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
    low = np.tril_indices_from(S)
    srmr = float(np.sqrt(np.mean(((S - sigma) / np.outer(sd, sd))[low] ** 2)))
    rmr = float(np.sqrt(np.mean((S - sigma)[low] ** 2)))
    dof, chi = float(fit["DoF"]), float(fit["chi2"])
    # semopy 的 CFI 未截斷（可能 <0 或 >1），依 Bentler 定義重算；GFI／AGFI 依 Jöreskog 與 Sörbom 定義（semopy 的 GFI 實為 NFI）
    chi_b, dof_b = float(fit["chi2 Baseline"]), float(fit["DoF Baseline"])
    denom = max(chi_b - dof_b, chi - dof, 0)
    cfi = 1 - max(chi - dof, 0) / denom if denom > 0 else 1.0
    W = np.linalg.solve(sigma, S)
    k = len(S)
    gfi = float(1 - np.trace((W - np.eye(k)) @ (W - np.eye(k))) / np.trace(W @ W))
    stats = {"chi2": chi, "df": dof, "p": float(fit["chi2 p-value"]) if dof > 0 else np.nan, "cfi": cfi, "tli": float(fit["TLI"]),
             "rmsea": float(fit["RMSEA"]), "srmr": srmr, "rmr": rmr, "gfi": gfi, "agfi": 1 - k * (k + 1) / 2 / dof * (1 - gfi) if dof > 0 else np.nan,
             "nfi": 1 - chi / chi_b if chi_b > 0 else np.nan, "ifi": (chi_b - chi) / (chi_b - dof) if chi_b > dof else np.nan,
             "chi2_df": chi / dof if dof > 0 else np.nan}
    base_p = float(st.chi2.sf(chi_b, dof_b))
    good = dof > 0 and base_p < .05 and cfi >= .90 and stats["rmsea"] <= .08 and srmr <= .08
    verdict = "模型恰好辨識，無法以適配指標評鑑" if dof == 0 else "整體適配可接受" if good else "整體適配未達一般建議標準"
    chi_text = f"χ²({int(dof)}) = {f2(chi)}，{pt(stats['p'])}，" if dof > 0 else ""
    text = (f"{chi_text}CFI = {nz(cfi, 3)}，TLI = {nz(stats['tli'], 3)}，RMSEA = {nz(stats['rmsea'], 3)}，SRMR = {nz(srmr, 3)}，{verdict}")
    return {"model": model, "est": est, "stats": stats, "text": text, "baseline_p": base_p}


def fit_checks(m: dict) -> list[dict]:
    s = m["stats"]

    def judge(name, value, ok, mid):
        return check(name, "pass" if ok else "warn" if mid else "fail", f"{name} = {nz(value, 3)}",
                     "" if ok else "檢視低負荷題項與修正指標，並以理論為依據修改模型。")

    if not s["df"] > 0:
        return [check("模型適配", "warn", "模型恰好辨識（df = 0），適配指標無法評鑑模型好壞")]
    out = [judge("CFI", s["cfi"], s["cfi"] >= .95, s["cfi"] >= .90), judge("TLI", s["tli"], s["tli"] >= .95, s["tli"] >= .90),
            judge("RMSEA", s["rmsea"], s["rmsea"] <= .06, s["rmsea"] <= .08), judge("SRMR", s["srmr"], s["srmr"] <= .08, s["srmr"] <= .10)]
    if m["baseline_p"] >= .05:
        out.append(check("題項間相關", "fail", "基線模型未被拒絕，題項彼此幾乎無相關", "適配指標在此情況下沒有意義，請檢查題項分組與資料。"))
    return out


def fit_tables(m: dict, note: str) -> list[dict]:
    s = m["stats"]
    return [table("模型適配指標", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1), ("cfi", "CFI"), ("tli", "TLI"), ("rmsea", "RMSEA"), ("srmr", "SRMR")],
                  [{"chi": f2(s["chi2"]), "df": str(int(s["df"])), "p": fp(s["p"]), **{k: nz(s[k], 3) for k in ("cfi", "tli", "rmsea", "srmr")}}],
                  note + " 最大概似估計。"),
            table("其他適配指標", [("cd", "χ²/df"), ("gfi", "GFI"), ("agfi", "AGFI"), ("nfi", "NFI"), ("ifi", "IFI"), ("rmr", "RMR")],
                  [{"cd": f2(s["chi2_df"]), **{k: nz(s[k], 3) for k in ("gfi", "agfi", "nfi", "ifi", "rmr")}}],
                  "常見參考標準：χ²/df < 3，GFI、AGFI、NFI、IFI > .90，RMR < .05（隨量尺單位改變）。")]


@register("cfa", "驗證性因素分析", "量表", "適配指標、標準化負荷量、組合信度 CR 與 AVE",
          [par("factors", "構面與題項", "columns_group", numeric_only=True, help="{構面名: [題項欄位]}")])
def cfa(df, p):
    factors = p["factors"]
    fnames = list(factors)
    data, alias, desc, note = prepare(df, factors, "構面", 3 if len(factors) == 1 else 2)
    items, n = list(alias), len(data)
    fail = "CFA 模型無法收斂。請檢查題項分組是否正確、反向題是否已反向計分，或增加樣本。"
    m = estimate(desc, data, fail)
    est, dof = m["est"], m["stats"]["df"]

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

    checks = fit_checks(m)
    if warn_load:
        checks.append(check("因素負荷量", "warn", f"{'、'.join(warn_load)} 標準化負荷量低於 .50", "確認反向題已反向計分或考慮刪題。"))
    if heywood:
        checks.append(check("Heywood case", "fail", "出現超過 1 的標準化負荷量（負的誤差變異）", "模型可能設定不當或樣本不足。"))
    if n < 200:
        checks.append(check("樣本量", "warn", f"N = {n}", "CFA 一般建議至少 200 筆。"))
    text = (f"驗證性因素分析（{len(fnames)} 個構面、{len(items)} 題，*N* = {n}）結果：{m['text']}。"
            + "；".join(f"{f} CR = {nz(v['cr'])}、AVE = {nz(v['ave'])}" for f, v in stats_f.items()) + "。")
    tables = [
        *fit_tables(m, note),
        table("因素負荷量", [("f", "構面"), ("item", "題項"), ("b", "B", 1), ("se", "SE", 1), ("beta", "標準化 λ"), ("p", "p", 1)], rows,
              "各構面第一題固定為 1，故無 *SE* 與 *p*。"),
        table("組合信度與平均變異抽取量", [("f", "構面"), ("k", "題數"), ("cr", "CR"), ("ave", "AVE")], frows)]
    if corrs:
        tables.append(table("構面相關", [("pair", "構面"), ("r", "r", 1), ("p", "p", 1)],
                            [{"pair": f"{c['a']} – {c['b']}", "r": nz(c["r"]), "p": fp(c["p"])} for c in corrs]))
    return result(tables, [{"type": "path", "title": "CFA 路徑圖", "nodes": nodes, "edges": edges}], checks, text,
                  {**m["stats"], "n": n, "factors": stats_f, "factor_correlations": corrs})
