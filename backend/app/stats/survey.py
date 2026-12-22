"""問卷與資料品質：項目分析、單一樣本 t、淨相關、複選題、適合度、評分者一致性、共同方法偏差、資料健檢。"""
from __future__ import annotations

import re
from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats as st
from statsmodels.stats.inter_rater import aggregate_raters, fleiss_kappa

from .base import AnalysisError, check, complete, f2, fdf, fp, nz, par, pt, register, result, stars, table
from .data import label_of
from .descriptive import cronbach, normality

SEP = r"[,，、;；]"


def _bar(title, names, values, key="mean"):
    return {"type": "bar", "title": title, "x": "name", "series": [key],
            "data": [{"name": n, key: v} for n, v in zip(names, values)]}


@register("item_analysis", "項目分析", "量表", "高低分組決斷值、校正後題總相關、刪題後 α 與單因素負荷量",
          [par("columns", "量表題項", "columns", numeric_only=True, help="同一份量表的題目；反向題請先反向計分，選 _r 欄。"),
           par("cut", "高低分組比例（%）", "number", False, 27)])
def item_analysis(df, p):
    cols, cut = p["columns"], p["cut"]
    if len(cols) < 3:
        raise AnalysisError("項目分析至少需要 3 個題項。")
    if not 0 < cut < 50:
        raise AnalysisError("高低分組比例必須大於 0、小於 50。")
    d, note = complete(df, cols, 10)
    X = d.to_numpy(float)
    total = X.sum(axis=1)
    n, k = X.shape
    order = np.sort(total)
    m = max(2, int(np.ceil(n * cut / 100 - 1e-9)))
    lo_cut, hi_cut = order[m - 1], order[n - m]
    if not lo_cut < hi_cut:
        raise AnalysisError("總分太集中，高分組與低分組分不開，無法做項目分析。")
    low, high = total <= lo_cut, total >= hi_cut
    alpha = cronbach(X)
    w, v = np.linalg.eigh(np.corrcoef(X, rowvar=False))
    load = v[:, -1] * np.sqrt(w[-1])
    load = -load if load.sum() < 0 else load
    rows, items = [], {}
    for i, c in enumerate(cols):
        a, b = X[high, i], X[low, i]
        cr = pv = np.nan
        if np.ptp(a) or np.ptp(b):
            unequal = st.levene(a, b, center="median").pvalue < .05
            res = st.ttest_ind(a, b, equal_var=not unequal)
            cr, pv = float(res.statistic), float(res.pvalue)
        elif a[0] != b[0]:
            cr, pv = np.inf * np.sign(a[0] - b[0]), 0.0
        rest = np.delete(X, i, axis=1)
        r = float(np.corrcoef(X[:, i], rest.sum(axis=1))[0, 1])
        ad = cronbach(rest)
        why = [t for t, bad in (("決斷值 < 3", not cr >= 3), ("題總相關 < .30", not r >= .30),
                                ("負荷量 < .45", not load[i] >= .45), ("刪題後 α 上升", ad > alpha + 1e-9)) if bad]
        items[c] = {"cr": cr, "p": pv, "item_total_r": r, "alpha_if_deleted": ad, "loading": load[i], "flags": why}
        rows.append({"item": c, "m": f2(X[:, i].mean()), "sd": f2(X[:, i].std(ddof=1)),
                     "cr": (f2(cr) if np.isfinite(cr) else "—") + stars(pv), "r": nz(r), "ad": nz(ad), "load": nz(load[i]),
                     "v": "建議檢視（" + "、".join(why) + "）" if why else "保留"})
    flagged = [c for c, x in items.items() if x["flags"]]
    checks = []
    neg = [c for c, x in items.items() if x["item_total_r"] < 0]
    if neg:
        checks.append(check("題項方向", "fail", f"{'、'.join(neg)} 與其他題總分呈負相關", "疑似反向題尚未反向計分，請先轉換再重跑。"))
    checks.append(check("項目篩選", "warn" if flagged else "pass",
                        f"{len(flagged)} 題未達至少一項判準" if flagged else "各題均通過判準",
                        "判準僅供參考，是否刪題由研究者依題意與理論決定。" if flagged else ""))
    text = (f"項目分析以總分前後 {f2(cut, 0)}% 分為高、低分組（高分組 *n* = {int(high.sum())}、低分組 *n* = {int(low.sum())}），"
            f"並檢視決斷值、校正後題總相關、刪題後 α 與單因素負荷量。整體 Cronbach's *α* = {nz(alpha)}，"
            + (f"其中 {'、'.join(flagged)} 未達至少一項判準，建議檢視後再決定是否保留。" if flagged else "各題均通過判準。"))
    return result(
        [table("項目分析摘要表", [("item", "題項"), ("m", "M", 1), ("sd", "SD", 1), ("cr", "決斷值 CR"), ("r", "校正後題總相關"),
                            ("ad", "刪題後 α"), ("load", "因素負荷量"), ("v", "判定")], rows,
               f"{note} 判準：CR ≥ 3、題總相關 ≥ .30、負荷量 ≥ .45、刪題後 α 不高於整體 α；負荷量以主成分法抽取單一成分。\\**p* < .05，\\*\\**p* < .01，\\*\\*\\**p* < .001。")],
        checks=checks, text=text, stats={"alpha": alpha, "items": items, "n": n, "n_high": int(high.sum()), "n_low": int(low.sum())})


@register("one_sample_t", "單一樣本 t 檢定", "比較", "平均數與指定值（如量表中間值）比較",
          [par("columns", "要檢定的分數", "columns", numeric_only=True),
           par("test_value", "檢定值", "number", help="例如五點量表的中間值填 3。")])
def one_sample_t(df, p):
    mu, rows, items, texts, checks = p["test_value"], [], {}, [], []
    for c in p["columns"]:
        d, _ = complete(df, [c], 3)
        x = d[c].to_numpy(float)
        n, sd, md = len(x), x.std(ddof=1), x.mean() - mu
        t, pv = st.ttest_1samp(x, mu)
        half = st.t.ppf(.975, n - 1) * sd / np.sqrt(n)
        es = md / sd
        items[c] = {"n": n, "mean": x.mean(), "sd": sd, "t": t, "df": n - 1, "p": pv, "mean_diff": md,
                    "ci_low": md - half, "ci_high": md + half, "d": es}
        rows.append({"v": c, "n": str(n), "m": f2(x.mean()), "sd": f2(sd), "md": f2(md), "t": f2(t), "df": str(n - 1),
                     "p": fp(pv), "ci": f"[{f2(md - half)}, {f2(md + half)}]", "d": f2(es)})
        verdict = f"顯著{'高於' if md > 0 else '低於'}{mu:g}" if pv < .05 else f"與 {mu:g} 之差異未達顯著"
        texts.append(f"{c}（*M* = {f2(x.mean())}，*SD* = {f2(sd)}）{verdict}，*t*({n - 1}) = {f2(t)}，{pt(pv)}，Cohen's *d* = {f2(es)}")
        status, *_, detail = normality(x)
        checks.append(check(f"常態性（{c}）", status, detail, "" if status == "pass" else "分配偏離常態；人數少時請保守解讀。"))
    return result(
        [table(f"單一樣本 t 檢定（檢定值 = {mu:g}）",
               [("v", "變項"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("md", "平均差"), ("t", "t", 1), ("df", "df", 1),
                ("p", "p", 1), ("ci", "平均差 95% CI"), ("d", "d", 1)], rows)],
        [_bar("平均數與檢定值", [*p["columns"], "檢定值"], [items[c]["mean"] for c in p["columns"]] + [mu])],
        checks, f"單一樣本 *t* 檢定顯示，{'；'.join(texts)}。", {"items": items, "test_value": mu})


@register("partial_correlation", "淨相關", "關聯", "排除控制變項影響後的相關",
          [par("columns", "要看相關的變項", "columns", numeric_only=True), par("controls", "控制變項", "columns", numeric_only=True)])
def partial_correlation(df, p):
    cols, ctr = p["columns"], p["controls"]
    if len(cols) < 2:
        raise AnalysisError("淨相關至少要選 2 個變項。")
    if set(cols) & set(ctr):
        raise AnalysisError("同一欄不可同時是要看相關的變項與控制變項。")
    q = len(ctr)
    d, note = complete(df, cols + ctr, q + 4)
    n, dof = len(d), len(d) - 2 - q
    Z = np.column_stack([np.ones(n), d[ctr].to_numpy(float)])
    Y = d[cols].to_numpy(float)
    E = Y - Z @ np.linalg.lstsq(Z, Y, rcond=None)[0]
    if (E.std(axis=0) <= 1e-8 * Y.std(axis=0)).any():
        raise AnalysisError("有變項可完全由控制變項算出（例如總分與其題項），扣掉後沒有剩下可分析的部分。")
    R = np.clip(np.corrcoef(E, rowvar=False), -1, 1)
    pairs, rows = [], []
    for i, j in combinations(range(len(cols)), 2):
        r = float(R[i, j])
        t = r * np.sqrt(dof / max(1 - r * r, 1e-15))
        pv = float(2 * st.t.sf(abs(t), dof))
        r0 = float(np.corrcoef(Y[:, i], Y[:, j])[0, 1])
        pairs.append({"a": cols[i], "b": cols[j], "r": r, "zero_order": r0, "p": pv, "df": dof})
        rows.append({"pair": f"{cols[i]} － {cols[j]}", "r0": nz(r0), "r": nz(r) + stars(pv), "df": str(dof), "p": fp(pv)})
    text = f"控制{'、'.join(ctr)}後，" + "；".join(
        f"{x['a']}與{x['b']}之淨相關{'達' if x['p'] < .05 else '未達'}顯著，*r*({dof}) = {nz(x['r'])}，{pt(x['p'])}（未控制時 *r* = {nz(x['zero_order'])}）"
        for x in pairs) + "。"
    return result(
        [table("淨相關", [("pair", "變項"), ("r0", "零階相關"), ("r", "淨相關"), ("df", "df", 1), ("p", "p", 1)], rows,
               f"{note} \\**p* < .05，\\*\\**p* < .01，\\*\\*\\**p* < .001。")],
        [{"type": "heatmap", "title": "淨相關矩陣", "labels": cols, "matrix": R}], [], text, {"pairs": pairs, "n": n})


@register("multiple_response", "複選題分析", "描述", "各選項的次數、回應百分比與觀察值百分比",
          [par("columns", "複選題欄位", "columns", help="每個選項一欄（0／1），或只選一欄用「, 、 ;」分隔的文字（Google 表單的格式）。")])
def multiple_response(df, p):
    cols = p["columns"]
    s = df[cols[0]]
    if len(cols) == 1 and not (pd.api.types.is_numeric_dtype(s) and s.dropna().isin([0, 1]).all()):
        picks = [{x.strip() for x in re.split(SEP, label_of(v)) if x.strip()} for v in s.dropna()]
        picks = [x for x in picks if x]
        names = list(dict.fromkeys(o for x in picks for o in sorted(x)))
        counts = {o: sum(o in x for x in picks) for o in names}
        counts = dict(sorted(counts.items(), key=lambda kv: -kv[1]))
        valid = len(picks)
        how = "以「, 、 ; ，；」拆開選項；選項文字本身若含這些符號會被拆開，請檢查下表。"
    else:
        bad = [c for c in cols if not (pd.api.types.is_numeric_dtype(df[c]) and df[c].dropna().isin([0, 1]).all())]
        if bad:
            raise AnalysisError(f"欄位「{'、'.join(bad)}」不是 0／1。多欄時每欄只能是 0（沒勾）或 1（有勾）；文字格式請一次只選一欄。")
        M = df[cols].fillna(0)
        valid = int((M.sum(axis=1) > 0).sum())
        counts = {c: int(M[c].sum()) for c in cols}
        how = "欄位值 1 代表有勾選；完全沒勾任何選項者不列入。"
    total = sum(counts.values())
    if not total:
        raise AnalysisError("沒有任何人勾選，無法分析。")
    if len(counts) > 50:
        raise AnalysisError("拆出來的選項超過 50 個，看起來不是複選題欄位。")
    rows = [{"o": o, "n": str(v), "pr": f2(v / total * 100), "pc": f2(v / valid * 100)} for o, v in counts.items()]
    rows.append({"o": "總和", "n": str(total), "pr": f2(100), "pc": f2(total / valid * 100)})
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
    text = (f"複選題有效填答者共 {valid} 人，合計 {total} 個回應。勾選比例最高的依序為"
            + "、".join(f"{o}（{f2(v / valid * 100)}%）" for o, v in top) + "。")
    return result(
        [table("複選題次數分配", [("o", "選項"), ("n", "次數"), ("pr", "回應百分比"), ("pc", "觀察值百分比")], rows,
               f"有效 *N* = {valid}。觀察值百分比加總可超過 100%。{how}")],
        [_bar("各選項勾選次數", list(counts), list(counts.values()), "count")], text=text,
        stats={"counts": counts, "valid": valid, "responses": total})


def _expected(text: str | None, names: list[str]) -> dict[str, float]:
    if not text:
        return {n: 1.0 for n in names}
    items = [x.strip() for x in re.split(r"[,，、;；\n]", text) if x.strip()]
    try:
        if all(re.search(r"[=＝]", x) for x in items):
            out = {k.strip(): float(v) for k, v in (re.split(r"[=＝]", x) for x in items)}
        else:
            values = [float(v) for x in items for v in re.split(r"[:：]", x)]
            if len(values) != len(names):
                raise AnalysisError(f"期望比例要有 {len(names)} 個數字，順序是：{'、'.join(names)}。")
            out = dict(zip(names, values))
    except ValueError as e:
        if isinstance(e, AnalysisError):
            raise
        raise AnalysisError("期望比例請寫成「男=1, 女=1」或「1:1」。") from None
    missing = [n for n in names if n not in out]
    if missing:
        raise AnalysisError(f"期望比例缺少類別：{'、'.join(missing)}。")
    if not all(v > 0 and np.isfinite(v) for v in out.values()):
        raise AnalysisError("期望比例必須都大於 0。")
    return out


@register("goodness_of_fit", "卡方適合度檢定", "關聯", "一個類別變項的人數分布是否符合期望比例",
          [par("column", "類別欄位", "column"),
           par("expected", "期望比例", "text", False, help="留空代表各類相等；可寫「男=1, 女=1」或依排序填「1:2:1」。")])
def goodness_of_fit(df, p):
    c = p["column"]
    s = df[c].dropna()
    counts = {label_of(k): int(v) for k, v in s.value_counts().sort_index().items()}
    if len(counts) > 30:
        raise AnalysisError("類別數超過 30，請先重新編碼合併類別。")
    exp = _expected(p["expected"], list(counts))
    names = list(exp)
    if len(names) < 2:
        raise AnalysisError("至少要有 2 個類別。")
    obs = np.array([counts.get(k, 0) for k in names], float)
    n = obs.sum()
    ratio = np.array([exp[k] for k in names])
    E = ratio / ratio.sum() * n
    chi, pv = st.chisquare(obs, E)
    dof, w = len(names) - 1, float(np.sqrt(chi / n))
    low = float((E < 5).mean())
    rows = [{"v": k, "o": str(int(o)), "e": f2(e), "r": f2(o - e), "z": f2((o - e) / np.sqrt(e))} for k, o, e in zip(names, obs, E)]
    text = (f"卡方適合度檢定顯示，{c}的次數分配與期望比例之差異{'達' if pv < .05 else '未達'}顯著，"
            f"χ²({dof}, *N* = {int(n)}) = {f2(chi)}，{pt(pv)}，Cohen's *w* = {nz(w)}。")
    return result(
        [table("觀察與期望次數", [("v", c), ("o", "觀察次數"), ("e", "期望次數"), ("r", "殘差"), ("z", "標準化殘差")], rows),
         table("卡方適合度檢定", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1), ("w", "w", 1)],
               [{"chi": f2(chi), "df": str(dof), "p": fp(pv), "w": nz(w)}])],
        [{"type": "bar", "title": "觀察與期望次數", "x": "name", "series": ["觀察", "期望"],
          "data": [{"name": k, "觀察": o, "期望": e} for k, o, e in zip(names, obs, E)]}],
        [check("期望次數", "pass" if low == 0 else "warn" if low <= .2 else "fail", f"期望次數 < 5 的類別占 {f2(low * 100)}%",
               "" if low == 0 else "請合併人數少的類別後重新分析。")],
        text, {"chi2": chi, "df": dof, "p": pv, "w": w, "n": int(n), "observed": dict(zip(names, obs)), "expected": dict(zip(names, E))})


def _kappa(a: np.ndarray, b: np.ndarray, cats: np.ndarray, weighted: bool) -> float:
    """a、b 為類別索引；weighted 時用二次加權（依類別的實際數值差距）。"""
    k = len(cats)
    O = np.zeros((k, k))
    np.add.at(O, (a, b), 1)
    O /= len(a)
    E = np.outer(O.sum(axis=1), O.sum(axis=0))
    W = (cats[:, None] - cats[None, :]).astype(float) ** 2 if weighted else 1.0 - np.eye(k)
    den = (W * E).sum()
    return float(1 - (W * O).sum() / den) if den > 0 else np.nan


def _icc(X: np.ndarray) -> dict:
    """ICC(2,1)、ICC(2,k)：雙向隨機、絕對一致（Shrout & Fleiss, 1979），含 95% CI。"""
    n, k = X.shape
    gm = X.mean()
    ssr, ssc = k * ((X.mean(axis=1) - gm) ** 2).sum(), n * ((X.mean(axis=0) - gm) ** 2).sum()
    sse = ((X - gm) ** 2).sum() - ssr - ssc
    msr, msc, mse = ssr / (n - 1), ssc / (k - 1), max(sse, 0) / ((n - 1) * (k - 1))
    if msr <= 0:
        raise AnalysisError("所有受評對象的分數都一樣，無法計算 ICC。")
    single = (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n)
    average = (msr - mse) / (msr + (msc - mse) / n)
    lo = hi = np.nan
    if mse > 1e-12:
        fj = msc / mse
        base = n * (1 + (k - 1) * single) - k * single
        v = (k - 1) * (n - 1) * (k * single * fj + base) ** 2 / ((n - 1) * (k * single * fj) ** 2 + base ** 2)
        a = k * msc + (k * n - k - n) * mse
        f_lo, f_hi = st.f.ppf(.975, n - 1, v), st.f.ppf(.975, v, n - 1)
        lo = n * (msr - f_lo * mse) / (f_lo * a + n * msr)
        hi = n * (f_hi * msr - mse) / (a + n * f_hi * msr)
    up = lambda r: k * r / (1 + (k - 1) * r)
    return {"icc_single": single, "icc_average": average, "single_low": lo, "single_high": hi,
            "average_low": up(lo), "average_high": up(hi)}


@register("rater_agreement", "評分者一致性", "量表", "一致百分比、Cohen's κ、Fleiss κ 或 ICC",
          [par("columns", "各評分者的欄位", "columns", help="每位評分者一欄，每一列是一個受評對象。"),
           par("scale", "評分的性質", "select", False, "nominal",
               [("nominal", "類別（沒有高低）"), ("ordinal", "等第（有高低順序）"), ("interval", "連續分數")])])
def rater_agreement(df, p):
    cols, scale = p["columns"], p["scale"]
    if len(cols) < 2:
        raise AnalysisError("至少要選 2 位評分者的欄位。")
    d, note = complete(df, cols, 3, varying=[])
    if scale != "nominal" and not all(pd.api.types.is_numeric_dtype(d[c]) for c in cols):
        raise AnalysisError("等第與連續分數必須是數字；文字等第請先到「資料集」用「重新編碼」轉成 1、2、3。")
    n, k = len(d), len(cols)
    pairs = list(combinations(range(k), 2))
    if scale == "interval":
        X = d.to_numpy(float)
        s = _icc(X)
        rows = [{"v": name, "icc": nz(s[key]), "ci": f"[{nz(s[lo])}, {nz(s[hi])}]"} for name, key, lo, hi in (
            ("ICC(2,1) 單一評分者", "icc_single", "single_low", "single_high"),
            (f"ICC(2,{k}) {k} 位平均", "icc_average", "average_low", "average_high"))]
        text = (f"以雙向隨機、絕對一致的組內相關係數檢視 {k} 位評分者對 {n} 個對象的評分，ICC(2,1) = {nz(s['icc_single'])}，"
                f"95% CI [{nz(s['single_low'])}, {nz(s['single_high'])}]；ICC(2,{k}) = {nz(s['icc_average'])}，"
                f"95% CI [{nz(s['average_low'])}, {nz(s['average_high'])}]。")
        return result([table("組內相關係數", [("v", "指標"), ("icc", "ICC"), ("ci", "95% CI")], rows, note)],
                      [_bar("各評分者平均分數", cols, X.mean(axis=0))], text=text,
                      stats={**s, "n": n, "k": k, "scale": scale, "main": s["icc_single"]})
    if scale == "nominal":
        raw = d.map(label_of).to_numpy()
        cats, codes = np.unique(raw, return_inverse=True)
        values = np.arange(len(cats))
    else:
        cats, codes = np.unique(d.to_numpy(float), return_inverse=True)
        values = cats
    codes = codes.reshape(n, k)
    if len(cats) < 2:
        raise AnalysisError("所有評分都是同一類，無法計算 κ（只能報告一致百分比 100%）。")
    if len(cats) > 30:
        raise AnalysisError("評分類別超過 30 種，請改選「連續分數」。")
    weighted = scale == "ordinal"
    rows, kappas, agrees = [], [], []
    for i, j in pairs:
        agree = float((codes[:, i] == codes[:, j]).mean())
        kap = _kappa(codes[:, i], codes[:, j], values, weighted)
        agrees.append(agree)
        kappas.append(kap)
        rows.append({"pair": f"{cols[i]} － {cols[j]}", "a": f2(agree * 100) + "%", "k": nz(kap)})
    all_agree = float((codes == codes[:, :1]).all(axis=1).mean())
    name = "二次加權 κ" if weighted else "Cohen's κ"
    stats = {"percent_agreement": all_agree, "pairwise_agreement": float(np.mean(agrees)), "kappas": kappas,
             "n": n, "k": k, "scale": scale, "main": kappas[0]}
    tables = [table("兩兩一致性", [("pair", "評分者"), ("a", "一致百分比"), ("k", name)], rows, note)]
    text = f"{k} 位評分者對 {n} 個對象的評分，全體完全一致百分比為 {f2(all_agree * 100)}%"
    if k == 2:
        text += f"，{name} = {nz(kappas[0])}。"
    else:
        fk = float(fleiss_kappa(aggregate_raters(codes)[0]))
        stats.update(fleiss_kappa=fk, main=fk)
        tables.append(table("Fleiss κ", [("k", "Fleiss κ"), ("a", "完全一致百分比")], [{"k": nz(fk), "a": f2(all_agree * 100) + "%"}],
                            "Fleiss κ 不加權，把等第當成一般類別。" if weighted else ""))
        text += f"，Fleiss *κ* = {nz(fk)}；兩兩{name}介於 {nz(np.nanmin(kappas))} 至 {nz(np.nanmax(kappas))}。"
    return result(tables, [_bar("兩兩一致百分比", [r["pair"] for r in rows], [a * 100 for a in agrees])], text=text, stats=stats)


@register("common_method", "共同方法偏差（Harman 單因子）", "量表", "未轉軸第一因子解釋的變異量",
          [par("columns", "全部量表題項", "columns", numeric_only=True)])
def common_method(df, p):
    cols = p["columns"]
    if len(cols) < 3:
        raise AnalysisError("至少需要 3 個題項。")
    d, note = complete(df, cols, max(len(cols) + 2, 10))
    eig = np.sort(np.linalg.eigvalsh(np.corrcoef(d.to_numpy(float), rowvar=False)))[::-1]
    share = eig / len(cols)
    nf = int((eig > 1).sum())
    first = float(share[0])
    shown = min(len(cols), max(nf, 3))
    rows = [{"f": str(i + 1), "e": f2(eig[i]), "p": f2(share[i] * 100), "c": f2(share[:i + 1].sum() * 100)} for i in range(shown)]
    text = (f"以 Harman 單因子檢定檢視共同方法偏差：未轉軸的第一因子解釋 {f2(first * 100)}% 的變異量，"
            f"{'低於' if first < .5 else '高於或等於'} 50% 的常用判準，特徵值大於 1 的因素有 {nf} 個。"
            "此方法敏感度低，僅能作為初步參考，不能排除共同方法偏差。")
    return result(
        [table("未轉軸主成分解釋量", [("f", "因素"), ("e", "特徵值"), ("p", "解釋變異量 %"), ("c", "累積 %")], rows, f"{note} 以主成分法抽取。")],
        [_bar("各因素解釋變異量（%）", [r["f"] for r in rows], share[:shown] * 100, "percent")],
        [check("第一因子解釋量", "pass" if first < .5 else "warn", f"{f2(first * 100)}%",
               "Harman 單因子法很少抓得到問題；建議在研究方法說明匿名、題目隨機排列等事前控制。")],
        text, {"first": first, "n_factors": nf, "n": len(d)})


def _rows(index) -> str:
    """列號（原始資料順序，從 1 起算）。"""
    ids = [int(i) + 1 for i in index]
    return "、".join(map(str, ids[:200])) + (f" 等（共 {len(ids)} 筆）" if len(ids) > 200 else "") if ids else "無"


@register("data_check", "資料健檢", "描述", "漏答、超出範圍、重複填答、直線作答與極端值",
          [par("columns", "題目欄位", "columns", False, help="建議勾量表題目；不選會檢查全部欄位。"),
           par("min", "最小可能值", "number", False), par("max", "最大可能值", "number", False)])
def data_check(df, p):
    cols = p["columns"] or list(df.columns)
    lo, hi = p["min"], p["max"]
    if lo is not None and hi is not None and not lo < hi:
        raise AnalysisError("最小可能值必須小於最大可能值。")
    num = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
    items = num if p["columns"] else [c for c in num if 3 <= df[c].nunique() <= 10 and (df[c].dropna() % 1 == 0).all()]
    miss = df[cols].isna()
    out = pd.DataFrame(False, index=df.index, columns=items)
    for c in items:
        if lo is not None:
            out[c] |= df[c] < lo
        if hi is not None:
            out[c] |= df[c] > hi

    def id_like(c):  # 流水號、時間戳記這類每列都不同的欄位，比對重複時略過
        s = df[c]
        whole = pd.api.types.is_numeric_dtype(s) and (s.dropna() % 1 == 0).all()
        return s.nunique() == len(df) and (whole or not pd.api.types.is_numeric_dtype(s))

    same = [c for c in df.columns if not id_like(c)]
    dup = df.index[df.duplicated(subset=same, keep="first")] if len(same) >= 2 else df.index[:0]
    straight = df.index[[False] * len(df)]
    if len(items) >= 3:
        sub = df[items]
        straight = df.index[(sub.notna().all(axis=1) & sub.nunique(axis=1).eq(1)).to_numpy()]
    sd = df[items].std()
    z = (df[items] - df[items].mean()) / sd.where(sd > 0)
    found = {"漏答": df.index[miss.any(axis=1)], "超出範圍": df.index[out.any(axis=1)], "重複列": dup,
             "整份勾同一個答案": straight, "極端值（|z| > 3）": df.index[(z.abs() > 3).any(axis=1)]}
    hint = {"漏答": "決定漏答太多者是否視為無效問卷，並在研究方法寫明標準。", "超出範圍": "多半是輸入錯誤，請回原始問卷核對。",
            "重複列": "確認是否同一人重複填答。", "整份勾同一個答案": "若有反向題仍全勾同一格，常視為無效問卷。",
            "極端值（|z| > 3）": "先確認是否輸入錯誤；真實的極端作答不應任意刪除。"}
    ranged = lo is not None or hi is not None
    rows = [{"k": k, "n": str(len(v)), "rows": "未檢查（沒有填可能值範圍）" if k == "超出範圍" and not ranged else _rows(v)}
            for k, v in found.items()]
    detail = [{"c": c, "miss": str(int(miss[c].sum())), "out": str(int(out[c].sum())) if c in items and ranged else "—"}
              for c in cols if miss[c].any() or (c in items and out[c].any())]
    tables = [table("資料健檢總覽", [("k", "檢查項目"), ("n", "筆數"), ("rows", "列號")], rows,
                    f"共 {len(df)} 筆。列號是原始資料的第幾筆（不含標題列）。直線作答與極端值檢查欄位：{'、'.join(items) or '無'}。"
                    "本分析只列出，不會刪除資料。")]
    if detail:
        tables.append(table("各欄漏答與超出範圍", [("c", "欄位"), ("miss", "漏答數"), ("out", "超出範圍數")], detail))
    checks = [check(k, "warn" if len(v) else "pass", f"{len(v)} 筆", hint[k] if len(v) else "") for k, v in found.items()
              if ranged or k != "超出範圍"]
    text = f"資料健檢（*N* = {len(df)}）結果：" + "、".join(
        f"{k} {len(v)} 筆" for k, v in found.items() if ranged or k != "超出範圍") + "。"
    return result(tables, [_bar("各項問題筆數", list(found), [len(v) for v in found.values()], "count")], checks, text,
                  {"n": len(df), "rows": {k: [int(i) + 1 for i in v] for k, v in found.items()}})
