"""單一受試、中斷時間序列、統合分析、德爾菲、層級分析（AHP）、系統易用性量表（SUS）。"""
from __future__ import annotations

import re
from fractions import Fraction
from itertools import combinations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats as st
from statsmodels.stats.stattools import durbin_watson

from .base import AnalysisError, check, complete, f2, fdf, fp, nz, par, pt, register, result, table
from .data import label_of
from .descriptive import cronbach, normality

GROUP_TIME = "追蹤與單一個案"
GROUP_SYNTH = "彙整研究與專家意見"


def _bar(title, names, values, key="mean"):
    return {"type": "bar", "title": title, "x": "name", "series": [key], "data": [{"name": n, key: v} for n, v in zip(names, values)]}


# ── 單一受試 ──────────────────────────────────────────────────────────
@register("single_case", "單一受試設計分析", GROUP_TIME, "一位（或少數）個案反覆測量：各階段平均、趨勢、PND 與 NAP",
          [par("score", "每次的分數", "column", numeric_only=True),
           par("phase", "階段欄", "column", help="資料要依時間先後排列；例如 A、A、B、B、A、B。"),
           par("direction", "希望分數往哪邊走", "select", False, "increase", [("increase", "越高越好"), ("decrease", "越低越好")])])
def single_case(df, p):
    sc, ph = p["score"], p["phase"]
    if sc == ph:
        raise AnalysisError("分數欄與階段欄不可相同。")
    d, note = complete(df, [sc, ph], 4, varying=[])
    y = d[sc].to_numpy(float)
    lab = d[ph].map(label_of).to_numpy()
    starts = [0, *[i for i in range(1, len(lab)) if lab[i] != lab[i - 1]], len(lab)]
    runs = [(lab[a], a, b) for a, b in zip(starts, starts[1:])]
    if len(runs) < 2:
        raise AnalysisError("階段欄只有一個階段，至少要有基線期和介入期（例如 A、B）。")
    if len(runs) > 12:
        raise AnalysisError("階段切換超過 12 次，請確認資料是依時間排序，且階段欄填的是 A、B 這類代號。")
    if any(b - a < 2 for _, a, b in runs):
        raise AnalysisError("每個階段至少要有 2 次測量。")
    values = [r[0] for r in runs]
    seen: dict[str, int] = {}
    names = []
    for v in values:
        seen[v] = seen.get(v, 0) + 1
        names.append(f"{v}{seen[v]}" if values.count(v) > 1 else v)
    sign = 1 if p["direction"] == "increase" else -1
    phases, rows = {}, []
    for name, (_, a, b) in zip(names, runs):
        x = y[a:b]
        slope = float(np.polyfit(np.arange(len(x)), x, 1)[0])
        phases[name] = {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)), "slope": slope,
                        "min": float(x.min()), "max": float(x.max())}
        rows.append({"p": name, "n": str(len(x)), "m": f2(x.mean()), "mdn": f2(np.median(x)),
                     "sd": f2(x.std(ddof=1)), "r": f"{f2(x.min())}–{f2(x.max())}", "s": f2(slope)})
    base = values[0]
    comparisons, crow = [], []
    for i in range(len(runs) - 1):
        if values[i] != base or values[i + 1] == base:
            continue
        a, b = y[runs[i][1]:runs[i][2]], y[runs[i + 1][1]:runs[i + 1][2]]
        best = a.max() if sign > 0 else a.min()
        pnd = float(np.mean(sign * (b - best) > 0) * 100)
        delta = sign * (b[:, None] - a[None, :])
        nap = float(((delta > 0) + .5 * (delta == 0)).mean())
        x = {"from": names[i], "to": names[i + 1], "mean_diff": float(b.mean() - a.mean()), "pnd": pnd, "nap": nap}
        comparisons.append(x)
        crow.append({"c": f"{names[i]} → {names[i + 1]}", "d": f2(x["mean_diff"]), "pnd": f"{f2(pnd, 1)}%", "nap": nz(nap)})
    if not comparisons:
        raise AnalysisError("找不到「基線 → 介入」的相鄰階段。")
    checks = []
    for name, v, r in zip(names, values, runs):
        if v != base:
            continue
        info = phases[name]
        if info["n"] < 5:
            checks.append(check(f"{name} 資料點數", "warn", f"只有 {info['n']} 次", "基線期常見建議至少 5 次（最少 3 次）且要穩定。"))
        spread = np.ptp(y[r[1]:r[2]])
        trending = sign * info["slope"] * (info["n"] - 1) > .5 * spread and spread > 0 and info["n"] >= 3
        checks.append(check(f"{name} 基線趨勢", "warn" if trending else "pass", f"每次平均變化 {f2(info['slope'])}",
                            "介入前就已經朝希望的方向變化，改善不一定是介入造成的。" if trending else ""))
    checks.append(check("視覺分析", "warn", "PND、NAP 只是摘要指標", "請同時看折線圖的水準、趨勢、變異與重疊情形；單一個案的結果不能直接推論到其他人。"))
    data = [{"name": str(i + 1), **{n: (float(y[i]) if a <= i < b else None) for n, (_, a, b) in zip(names, runs)}} for i in range(len(y))]
    figure = {"type": "line", "title": f"{sc}的逐次變化（橫軸：第幾次測量）", "x": "name", "series": names, "data": data, "dots": True}
    text = (f"單一受試資料共 {len(y)} 次測量，階段依序為 {'、'.join(names)}。"
            + "；".join(f"{n} 平均 = {f2(v['mean'])}（*n* = {v['n']}）" for n, v in phases.items()) + "。"
            + "".join(f"{x['from']} 至 {x['to']}：平均變化 {f2(x['mean_diff'])}，PND = {f2(x['pnd'], 1)}%，NAP = {nz(x['nap'])}。" for x in comparisons))
    tables = [table("各階段描述統計", [("p", "階段"), ("n", "n", 1), ("m", "M", 1), ("mdn", "Mdn", 1), ("sd", "SD", 1), ("r", "全距"), ("s", "趨勢斜率")],
                    rows, note),
              table("相鄰階段比較", [("c", "比較"), ("d", "平均差"), ("pnd", "PND"), ("nap", "NAP")], crow,
                    "PND：介入期中超過基線最佳值的百分比。NAP：任取基線與介入各一點，介入點較好的比例（同分算一半）；.50 代表沒有差別。")]
    return result(tables, [figure], checks, text,
                  {"phases": phases, "comparisons": comparisons, "direction": p["direction"], "n": len(y)})


# ── 中斷時間序列 ──────────────────────────────────────────────────────
def _timeline(s: pd.Series, start: str):
    """時間欄與介入點轉成可比大小的值與顯示文字。"""
    if pd.api.types.is_numeric_dtype(s):
        try:
            return s.to_numpy(float), float(start), [label_of(v) for v in s]
        except ValueError:
            raise AnalysisError("時間欄是數字，「介入點」也請填數字。") from None
    try:
        when = pd.to_datetime(s, format="mixed")
        cut = pd.to_datetime(start)
    except (ValueError, TypeError, OverflowError):
        raise AnalysisError("看不懂時間格式。請用數字（1、2、3…）或日期（例如 2024-03-01、2024-03）。") from None
    labels = [v.strftime("%Y-%m-%d") for v in when]
    return when.to_numpy(), cut.to_datetime64(), labels


@register("interrupted_ts", "中斷時間序列分析", GROUP_TIME, "某個時間點實施措施，比較前後的水準與趨勢（分段迴歸）",
          [par("time", "時間欄", "column", help="數字或日期；各時間點間隔要大致相等。"),
           par("value", "每個時間點的數值", "column", numeric_only=True),
           par("start", "介入從哪個時間點開始", "text", help="填時間欄裡的值，例如 13 或 2024-03-01；這一點起算介入後。")])
def interrupted_ts(df, p):
    tc, vc = p["time"], p["value"]
    if tc == vc:
        raise AnalysisError("時間欄與數值欄不可相同。")
    d, note = complete(df, [tc, vc], 8, varying=[vc])
    when, cut, labels = _timeline(d[tc], str(p["start"]).strip())
    order = np.argsort(when, kind="stable")
    when, labels = when[order], [labels[i] for i in order]
    y = d[vc].to_numpy(float)[order]
    if len(np.unique(when)) < len(when):
        raise AnalysisError("同一個時間點有多筆資料，請先彙整成每個時間點一筆。")
    post = when >= cut
    n, n1 = len(y), int(post.sum())
    if n - n1 < 3 or n1 < 3:
        raise AnalysisError(f"介入前後都至少要 3 個時間點（目前前 {n - n1}、後 {n1}）。")
    t = np.arange(1, n + 1, dtype=float)
    t0 = t[post][0]
    X = np.column_stack([np.ones(n), t, post.astype(float), np.where(post, t - t0, 0)])
    lags = int(np.floor(4 * (n / 100) ** (2 / 9)))
    ols = sm.OLS(y, X).fit()
    if ols.ssr <= 1e-12 * max(((y - y.mean()) ** 2).sum(), 1):
        raise AnalysisError("資料完全落在線上，沒有誤差可估計；請確認是否為實際觀測值。")
    fit = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags, "use_correction": True}, use_t=True)
    dw = float(durbin_watson(ols.resid))
    ci = fit.conf_int()
    names = ["起始水準", "介入前斜率", "水準變化", "斜率變化"]
    co, rows = {}, []
    for i, name in enumerate(names):
        co[name] = {"b": float(fit.params[i]), "se": float(fit.bse[i]), "ci_low": float(ci[i][0]), "ci_high": float(ci[i][1]),
                    "p": float(fit.pvalues[i])}
        rows.append({"v": name, "b": f2(fit.params[i], 3), "se": f2(fit.bse[i], 3), "t": f2(fit.tvalues[i]), "p": fp(fit.pvalues[i]),
                     "ci": f"[{f2(ci[i][0], 3)}, {f2(ci[i][1], 3)}]"})
    bad = dw < 1.5 or dw > 2.5
    checks = [check("殘差自我相關", "warn" if bad else "pass", f"Durbin–Watson = {f2(dw)}（接近 2 較理想）",
                    "相鄰時間點的誤差有關聯；標準誤已用 Newey–West 調整，但仍建議考慮 ARIMA 類模型。" if bad else ""),
              check("時間點數", "pass" if min(n - n1, n1) >= 8 else "warn", f"介入前 {n - n1} 點、介入後 {n1} 點",
                    "" if min(n - n1, n1) >= 8 else "前後各少於 8 點時估計很不穩定。"),
              check("其他同時發生的事", "warn", "沒有對照序列", "同一時間的其他政策、事件或季節變化都可能造成改變，請在論文中說明。")]
    base = fit.params[0] + fit.params[1] * t
    data = [{"name": labels[i], "實際值": y[i], "模型線": float(fit.fittedvalues[i]),
             "若照原趨勢": float(base[i]) if post[i] else None} for i in range(n)]
    figure = {"type": "line", "title": f"{vc}的中斷時間序列（自 {labels[int(t0) - 1]} 起為介入後）", "x": "name",
              "series": ["實際值", "模型線", "若照原趨勢"], "data": data, "dots": True}
    say = lambda k: (f"{k} = {f2(co[k]['b'])}，95% CI [{f2(co[k]['ci_low'])}, {f2(co[k]['ci_high'])}]，{pt(co[k]['p'])}")
    text = (f"以分段迴歸分析中斷時間序列（介入前 {n - n1} 點、介入後 {n1} 點），標準誤採 Newey–West 法（lag = {lags}）。"
            f"{say('水準變化')}；{say('斜率變化')}。Durbin–Watson = {f2(dw)}。")
    return result([table("分段迴歸係數", [("v", "項目"), ("b", "B", 1), ("se", "SE", 1), ("t", "t", 1), ("p", "p", 1), ("ci", "95% CI")], rows,
                         f"{note} 時間以第 1、2、3… 期計（假設間隔相等）；水準變化是介入第一期的跳升量。Newey–West lag = {lags}。")],
                  [figure], checks, text, {"coefficients": co, "durbin_watson": dw, "lags": lags, "n_pre": n - n1, "n_post": n1})


# ── 統合分析 ──────────────────────────────────────────────────────────
@register("meta_analysis", "統合分析", GROUP_SYNTH, "合併多篇研究的效果量：森林圖、異質性、預測區間與發表偏誤檢查",
          [par("study", "研究名稱欄", "column"),
           par("effect", "效果量欄", "column", numeric_only=True, help="比值型（OR、RR、HR）請先取自然對數。"),
           par("se", "標準誤欄", "column", False, numeric_only=True, help="標準誤和變異數擇一。"),
           par("variance", "變異數欄", "column", False, numeric_only=True),
           par("model", "模型", "select", False, "random", [("random", "隨機效果（DerSimonian–Laird）"), ("fixed", "固定效果")]),
           par("log_ratio", "效果量是取過對數的比值", "boolean", False, False, help="勾選後，結果會轉回原本的比值。")])
def meta_analysis(df, p):
    sc, ec, se_c, var_c = p["study"], p["effect"], p["se"], p["variance"]
    if bool(se_c) == bool(var_c):
        raise AnalysisError("「標準誤欄」和「變異數欄」請剛好選一個。")
    used = se_c or var_c
    if len({sc, ec, used}) < 3:
        raise AnalysisError("研究名稱、效果量、標準誤／變異數要是不同欄位。")
    d, note = complete(df, [sc, ec, used], 2, varying=[])
    k = len(d)
    if k > 200:
        raise AnalysisError("研究數超過 200，請分批分析。")
    y = d[ec].to_numpy(float)
    u = d[used].to_numpy(float)
    if (u <= 0).any():
        raise AnalysisError("標準誤／變異數必須全部大於 0。")
    v = u ** 2 if se_c else u
    names = [label_of(x) for x in d[sc]]
    w = 1 / v
    fixed = float((w * y).sum() / w.sum())
    Q = float((w * (y - fixed) ** 2).sum())
    dfq = k - 1
    tau2 = max(0.0, (Q - dfq) / float(w.sum() - (w ** 2).sum() / w.sum()))
    i2 = max(0.0, (Q - dfq) / Q) if Q > 0 else 0.0
    q_p = float(st.chi2.sf(Q, dfq))
    random = p["model"] == "random"
    ws = 1 / (v + tau2) if random else w
    mu = float((ws * y).sum() / ws.sum())
    se = float(np.sqrt(1 / ws.sum()))
    lo, hi = mu - 1.959964 * se, mu + 1.959964 * se
    z = mu / se
    pv = float(2 * st.norm.sf(abs(z)))
    pred = None
    if random and k >= 3:
        half = float(st.t.ppf(.975, k - 2)) * np.sqrt(tau2 + se ** 2)
        pred = (mu - half, mu + half)
    egger = None
    s = np.sqrt(v)
    if k >= 3 and np.ptp(s) > 1e-12 * s.max():
        fit = sm.OLS(y / s, sm.add_constant(1 / s)).fit()
        egger = {"intercept": float(fit.params[0]), "se": float(fit.bse[0]), "t": float(fit.tvalues[0]),
                 "df": k - 2, "p": float(fit.pvalues[0])}
    ratio = bool(p["log_ratio"])
    if ratio and (np.abs(np.r_[y - 1.959964 * s, y + 1.959964 * s]) > 50).any():
        raise AnalysisError("數值太大，不像取過對數的比值。請確認效果量已取自然對數，或取消勾選。")
    tr = (lambda a: float(np.exp(a))) if ratio else float
    weight = ws / ws.sum()
    studies = [{"label": n, "est": tr(a), "low": tr(a - 1.959964 * b), "high": tr(a + 1.959964 * b), "weight": float(c)}
               for n, a, b, c in zip(names, y, s, weight)]
    model_name = "隨機效果模型（DerSimonian–Laird）" if random else "固定效果模型（反變異數加權）"
    summary = {"label": "合併結果", "est": tr(mu), "low": tr(lo), "high": tr(hi),
               "pred_low": tr(pred[0]) if pred else None, "pred_high": tr(pred[1]) if pred else None}
    ci_text = lambda a, b: f"[{f2(a)}, {f2(b)}]"
    rows = [{"s": x["label"], "e": f2(x["est"]), "ci": ci_text(x["low"], x["high"]), "w": f"{f2(x['weight'] * 100, 1)}%"} for x in studies]
    rows.append({"s": "合併結果", "e": f2(summary["est"]), "ci": ci_text(summary["low"], summary["high"]), "w": "100.0%"})
    het = {"q": f2(Q), "df": str(dfq), "p": fp(q_p), "i2": f"{f2(i2 * 100, 1)}%", "tau": f2(tau2, 4),
           "pi": ci_text(summary["pred_low"], summary["pred_high"]) if pred else "—"}
    tables = [table("各研究與合併效果量", [("s", "研究"), ("e", "比值" if ratio else "效果量"), ("ci", "95% CI"), ("w", "權重")], rows,
                    f"{note} {model_name}。" + ("輸入為對數值，表中已取指數。" if ratio else "")),
              table("異質性", [("q", "Q", 1), ("df", "df", 1), ("p", "p", 1), ("i2", "I²"), ("tau", "τ²"), ("pi", "95% 預測區間")], [het],
                    "預測區間（Higgins 等，2009）僅隨機效果且研究數 ≥ 3 時計算；τ² 在對數／原始效果量尺度上。")]
    checks = [check("異質性", "warn" if i2 >= .5 else "pass", f"*I*² = {f2(i2 * 100, 1)}%，Q 檢定 {pt(q_p)}",
                    "研究之間差異大，合併值需保守解讀，建議做次團體或敏感度分析。" if i2 >= .5 else "")]
    if i2 >= .5 and not random:
        checks.append(check("模型選擇", "warn", "異質性高卻用固定效果", "建議改用隨機效果模型。"))
    if k < 5:
        checks.append(check("研究數", "warn", f"只有 {k} 篇", "τ² 與 I² 估計很不穩定。"))
    if egger:
        tables.append(table("Egger 迴歸檢定", [("b", "截距"), ("se", "SE", 1), ("t", "t", 1), ("df", "df", 1), ("p", "p", 1)],
                            [{"b": f2(egger["intercept"]), "se": f2(egger["se"]), "t": f2(egger["t"]), "df": str(egger["df"]), "p": fp(egger["p"])}]))
    if k < 10:
        checks.append(check("發表偏誤", "warn", f"研究數 {k} 少於 10", "Egger 檢定力很低，不顯著不代表沒有發表偏誤。"))
    elif egger:
        bad = egger["p"] < .05
        checks.append(check("發表偏誤", "warn" if bad else "pass", f"Egger 截距 {pt(egger['p'])}",
                            "漏斗圖可能不對稱，原因可能是發表偏誤或小型研究效應。" if bad else ""))
    figure = {"type": "forest", "title": "森林圖", "null": 1 if ratio else 0, "log": ratio, "refs": [],
              "xLabel": "比值（對數刻度）" if ratio else ec, "rows": studies, "summary": summary}
    measure = "合併比值" if ratio else "合併效果量"
    text = (f"以{model_name}合併 {k} 篇研究，{measure} = {f2(summary['est'])}，95% CI {ci_text(summary['low'], summary['high'])}，"
            f"*z* = {f2(z)}，{pt(pv)}。異質性：*Q*({dfq}) = {f2(Q)}，{pt(q_p)}，*I*² = {f2(i2 * 100, 1)}%，τ² = {f2(tau2, 4)}。")
    if pred:
        text += f"95% 預測區間為 {ci_text(summary['pred_low'], summary['pred_high'])}。"
    if egger:
        text += f"Egger 檢定截距 = {f2(egger['intercept'])}，{pt(egger['p'])}" + ("（研究數少於 10，僅供參考）。" if k < 10 else "。")
    return result(tables, [figure], checks, text,
                  {"k": k, "pooled": summary["est"], "ci_low": summary["low"], "ci_high": summary["high"], "p": pv, "z": z,
                   "pred_low": summary["pred_low"], "pred_high": summary["pred_high"], "q": Q, "q_df": dfq, "q_p": q_p,
                   "i2": i2, "tau2": tau2, "egger": egger, "log_ratio": ratio, "model": p["model"]})


# ── 德爾菲 ────────────────────────────────────────────────────────────
# 共識判準（寫在這裡方便修改；論文請依自己引用的文獻調整）：
#   達成共識：同意比例 ≥ 75% 且 四分位差 QD ≤ 0.6 ×（滿分 − 1）／4（五點量表即 QD ≤ 0.6）
#   部分共識：兩項只符合一項
#   未達共識：兩項都不符合
# QD =（Q3 − Q1）／2；CV = 標準差／平均數（僅列出，不納入判定）。
# 「同意」預設為分數 ≥ 無條件進位（0.75 × 滿分），例如 5 點量表為 4 分以上。
AGREE_SHARE = .75
QD_LIMIT_5PT = .6


@register("delphi", "德爾菲專家共識分析", GROUP_SYNTH, "多位專家對多個題目評分：集中量數、四分位差、同意比例與 Kendall's W",
          [par("items", "各題目欄", "columns", numeric_only=True, help="每一列是一位專家，每一欄是一個題目。"),
           par("max_score", "量表滿分", "number", False, 5),
           par("agree_from", "幾分以上算同意", "number", False, help="留空時取滿分的 75% 無條件進位（5 點量表為 4）。")])
def delphi(df, p):
    cols, top = p["items"], p["max_score"]
    if len(cols) < 2:
        raise AnalysisError("請至少選 2 個題目。")
    if not 2 <= top <= 100:
        raise AnalysisError("量表滿分請填 2 到 100。")
    agree = p["agree_from"] if p["agree_from"] is not None else float(np.ceil(.75 * top))
    if not 0 < agree <= top:
        raise AnalysisError("「幾分以上算同意」必須大於 0 且不超過滿分。")
    d, note = complete(df, cols, 3, varying=[])
    X = d.to_numpy(float)
    m, n = X.shape
    if X.min() < 0 or X.max() > top:
        raise AnalysisError(f"分數必須在 0 到 {top:g} 之間，資料中出現超出範圍的值；請確認滿分設定。")
    limit = QD_LIMIT_5PT * (top - 1) / 4
    items, rows = {}, []
    for i, c in enumerate(cols):
        x = X[:, i]
        q1, q3 = np.percentile(x, [25, 75])
        qd = float((q3 - q1) / 2)
        mean, sd = float(x.mean()), float(x.std(ddof=1))
        share = float(np.mean(x >= agree))
        passed = (share >= AGREE_SHARE - 1e-12) + (qd <= limit + 1e-12)
        verdict = ("未達共識", "部分共識", "達成共識")[passed]
        cv = sd / mean if mean else None
        items[c] = {"mean": mean, "median": float(np.median(x)), "sd": sd, "qd": qd, "cv": cv, "agreement": share, "verdict": verdict}
        rows.append({"i": c, "m": f2(mean), "mdn": f2(np.median(x)), "sd": f2(sd), "qd": f2(qd), "cv": nz(cv) if cv is not None else "—",
                     "a": f"{f2(share * 100, 1)}%", "v": verdict})
    ranks = st.rankdata(X, axis=1)
    R = ranks.sum(axis=0)
    ties = sum(float((c ** 3 - c).sum()) for c in (np.unique(r, return_counts=True)[1] for r in X))
    den = m ** 2 * (n ** 3 - n) - m * ties
    W = chi = pv = None
    if den > 0:
        W = float(12 * ((R - R.mean()) ** 2).sum() / den)
        chi = float(m * (n - 1) * W)
        pv = float(st.chi2.sf(chi, n - 1))
    done = [c for c, x in items.items() if x["verdict"] == "達成共識"]
    checks = [check("專家人數", "pass" if m >= 10 else "warn", f"{m} 位", "" if m >= 10 else "德爾菲常見建議 10 位以上；人數少時比例很容易大幅跳動。")]
    if W is None:
        checks.append(check("Kendall's W", "warn", "每位專家給所有題目的分數都相同", "無法比較題目之間的排序，W 無法計算。"))
    text = (f"共 {m} 位專家評定 {n} 個題目（滿分 {top:g}）。以同意比例 ≥ 75%（{agree:g} 分以上）且四分位差 ≤ {f2(limit)} 為共識標準，"
            f"{len(done)} 題達成共識。"
            + (f"Kendall's *W* = {nz(W)}，χ²({n - 1}) = {f2(chi)}，{pt(pv)}。" if W is not None else "Kendall's W 無法計算。"))
    tables = [table("各題統計與共識判定", [("i", "題目"), ("m", "M", 1), ("mdn", "Mdn", 1), ("sd", "SD", 1), ("qd", "四分位差"), ("cv", "CV", 1),
                                  ("a", "同意比例"), ("v", "判定")], rows,
                    f"{note} 達成共識：同意比例 ≥ 75% 且四分位差 ≤ {f2(limit)}；只符合一項為部分共識。四分位數採線性內插（與部分軟體略有不同）。"),
              table("專家意見一致性", [("w", "Kendall's W"), ("chi", "χ²"), ("df", "df", 1), ("p", "p", 1)],
                    [{"w": nz(W), "chi": f2(chi), "df": str(n - 1), "p": fp(pv)}],
                    "已做同分校正。W 衡量專家對題目高低「排序」是否一致（0–1），不是分數高低的共識。")]
    return result(tables, [_bar("各題平均分數", cols, X.mean(axis=0))], checks, text,
                  {"items": items, "w": W, "chi2": chi, "p": pv, "n_experts": m, "n_items": n, "agree_from": agree, "qd_limit": limit})


# ── AHP ───────────────────────────────────────────────────────────────
RI = [0, 0, 0, .58, .90, 1.12, 1.24, 1.32, 1.41, 1.45, 1.49, 1.51, 1.48, 1.56, 1.57, 1.59]


def _ratio(v, col: str) -> float:
    try:
        text = str(v).strip().replace("／", "/").replace(" ", "")
        x = float(Fraction(text)) if "/" in text else float(text)
    except (ValueError, ZeroDivisionError):
        raise AnalysisError(f"欄位「{col}」的值「{v}」看不懂。請填 1–9，或 1/3 這種倒數（Excel 中請把儲存格設成「文字」，以免被當成日期）。") from None
    if not 1 / 9 - 1e-3 <= x <= 9 + 1e-9:
        raise AnalysisError(f"欄位「{col}」的值「{v}」超出 1/9 到 9 的範圍。")
    return x


def _priority(A: np.ndarray) -> tuple[np.ndarray, float]:
    values, vectors = np.linalg.eig(A)
    i = int(np.argmax(values.real))
    w = np.abs(vectors[:, i].real)
    return w / w.sum(), float(values[i].real)


@register("ahp", "層級分析法（AHP）", GROUP_SYNTH, "由專家兩兩比較算出各項目的權重，並檢查判斷是否前後一致",
          [par("columns", "兩兩比較欄", "columns", help="欄名寫成「甲:乙」；值是甲相對於乙的重要程度（1–9，乙較重要就填 1/3 等）。")])
def ahp(df, p):
    cols = p["columns"]
    items: list[str] = []
    pairs = []
    for c in cols:
        parts = [x.strip() for x in re.split(r"[:：]", c)]
        if len(parts) != 2 or not all(parts) or parts[0] == parts[1]:
            raise AnalysisError(f"欄名「{c}」要寫成「甲:乙」（兩個不同的項目，中間用冒號）。")
        for x in parts:
            if x not in items:
                items.append(x)
        pairs.append((parts[0], parts[1]))
    seen = [frozenset(x) for x in pairs]
    if len(set(seen)) < len(seen):
        dup = next(x for i, x in enumerate(pairs) if seen[i] in seen[:i])
        raise AnalysisError(f"「{dup[0]}」和「{dup[1]}」這組比較重複了，請只留一欄。")
    n = len(items)
    if not 2 <= n <= 15:
        raise AnalysisError("項目數需為 2 到 15 個（欄位至少選一組比較）。")
    missing = [f"{a}:{b}" for a, b in combinations(items, 2) if frozenset((a, b)) not in seen]
    if missing:
        raise AnalysisError(f"缺少這些比較：{'、'.join(missing[:10])}。每兩個項目都要比一次，請確認欄位都有勾選。")
    d = df[cols].dropna()
    if not len(d):
        raise AnalysisError("沒有任何一位專家把所有比較都填完。")
    matrices = []
    for _, row in d.iterrows():
        A = np.eye(n)
        for c, (a, b) in zip(cols, pairs):
            i, j = items.index(a), items.index(b)
            A[i, j] = _ratio(row[c], c)
            A[j, i] = 1 / A[i, j]
        matrices.append(A)
    G = np.exp(np.mean([np.log(A) for A in matrices], axis=0))
    w, lam = _priority(G)

    def consistency(lmax):
        ci = max((lmax - n) / (n - 1), 0.0)
        return ci, ci / RI[n] if RI[n] else 0.0

    ci, cr = consistency(lam)
    each = [consistency(_priority(A)[1])[1] for A in matrices]
    order = np.argsort(-w)
    rank = {items[i]: r + 1 for r, i in enumerate(order)}
    rows = [{"i": items[i], "w": nz(w[i], 3), "r": str(rank[items[i]])} for i in range(n)]
    dropped = len(df) - len(d)
    note = f"專家 {len(d)} 位" + (f"（{dropped} 列有缺漏未納入）" if dropped else "") + "；以各比較值的幾何平均整合後，取最大特徵向量為權重。"
    bad = [i + 1 for i, x in enumerate(each) if x > .10]
    checks = [check("整合矩陣一致性", "pass" if cr <= .10 else "fail", f"CR = {nz(cr, 3)}",
                    "" if cr <= .10 else "超過 .10，判斷前後矛盾，建議請專家重新檢視比較。"),
              check("個別專家一致性", "warn" if bad else "pass",
                    f"第 {'、'.join(map(str, bad[:10]))} 位（依有效資料順序）CR > .10" if bad else "每位專家 CR ≤ .10",
                    "整合後一致不代表個別一致，建議請這些專家修正，或在論文說明處理方式。" if bad else "")]
    text = (f"以層級分析法整合 {len(d)} 位專家的兩兩比較（幾何平均）。各項目權重依序為"
            + "、".join(f"{items[i]}（{nz(w[i], 3)}）" for i in order)
            + f"。λmax = {f2(lam, 3)}，CI = {nz(ci, 3)}，CR = {nz(cr, 3)}，" + ("符合一致性標準（≤ .10）。" if cr <= .10 else "未達一致性標準（≤ .10）。"))
    tables = [table("項目權重", [("i", "項目"), ("w", "權重"), ("r", "排序")], rows, note),
              table("一致性檢查", [("l", "λmax"), ("ci", "CI", 1), ("ri", "RI", 1), ("cr", "CR", 1)],
                    [{"l": f2(lam, 3), "ci": nz(ci, 3), "ri": nz(RI[n]), "cr": nz(cr, 3)}], "RI 採 Saaty 隨機指標；CR = CI/RI，兩個項目時恆為 0。")]
    return result(tables, [_bar("各項目權重", [items[i] for i in order], w[order], "weight")], checks, text,
                  {"weights": dict(zip(items, w)), "lambda_max": lam, "ci": ci, "cr": cr, "expert_cr": each, "n_experts": len(d)})


# ── SUS ───────────────────────────────────────────────────────────────
@register("sus", "系統易用性量表（SUS）", GROUP_SYNTH, "10 題 SUS 的標準計分（0–100），並和常用基準 68 分比較",
          [par("columns", "SUS 第 1 到第 10 題", "columns", numeric_only=True, help="依題號 1 到 10 的順序勾選；填原始的 1–5 分，偶數題不要先反向。")])
def sus(df, p):
    cols = p["columns"]
    if len(cols) != 10:
        raise AnalysisError(f"SUS 固定是 10 題，目前勾了 {len(cols)} 題。")
    d, note = complete(df, cols, 2, varying=[])
    X = d.to_numpy(float)
    if (X != np.round(X)).any() or X.min() < 1 or X.max() > 5:
        raise AnalysisError("SUS 每題只能是 1 到 5 的整數。")
    C = np.where(np.arange(10) % 2 == 0, X - 1, 5 - X)
    scores = C.sum(axis=1) * 2.5
    n = len(scores)
    mean, sd = float(scores.mean()), float(scores.std(ddof=1))
    half = float(st.t.ppf(.975, n - 1)) * sd / np.sqrt(n)
    t = pv = None
    if sd > 0:
        r = st.ttest_1samp(scores, 68)
        t, pv = float(r.statistic), float(r.pvalue)
    checks = []
    alpha = cronbach(C)
    if np.isfinite(alpha):
        checks.append(check("作答一致性", "pass" if alpha >= .7 else "warn", f"計分轉換後 Cronbach's *α* = {nz(alpha)}",
                            "" if alpha >= .7 else "偏低；請確認題號順序正確、偶數題沒有事先反向，也留意是否有人沒看清反向題。"))
    odd_even = int(np.sum((X.std(axis=1) == 0) & (X[:, 0] != 3)))
    if odd_even:
        checks.append(check("整份同一答案", "warn", f"{odd_even} 人 10 題都填一樣", "SUS 正反題交錯，整份同分通常代表沒有仔細作答。"))
    if n < 12:
        checks.append(check("人數", "warn", f"只有 {n} 人", "平均分數的信賴區間很寬。"))
    bins = np.arange(0, 101, 10)
    hist = np.histogram(scores, bins)[0]
    figure = {"type": "histogram", "title": "SUS 分數分布", "data": [{"bin": f"{a}–{a + 10}", "count": int(c)} for a, c in zip(bins[:-1], hist)]}
    tables = [table("SUS 分數描述", [("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("mdn", "Mdn", 1), ("r", "全距"), ("ci", "95% CI")],
                    [{"n": str(n), "m": f2(mean), "sd": f2(sd), "mdn": f2(np.median(scores)),
                      "r": f"{f2(scores.min(), 1)}–{f2(scores.max(), 1)}", "ci": f"[{f2(mean - half)}, {f2(mean + half)}]"}],
                    f"{note} 奇數題得分 − 1、偶數題 5 − 得分，加總 × 2.5（0–100，不是百分比）。"),
              table("與基準 68 分比較（單一樣本 t 檢定）", [("d", "平均差"), ("t", "t", 1), ("df", "df", 1), ("p", "p", 1)],
                    [{"d": f2(mean - 68), "t": f2(t), "df": str(n - 1), "p": fp(pv)}], "68 分是跨系統彙整常用的平均基準（Sauro, 2011）。"),
              table("每人分數", [("i", "有效資料序號"), ("s", "SUS 分數")],
                    [{"i": str(i + 1), "s": f2(v, 1)} for i, v in enumerate(scores[:200])],
                    "只列前 200 位。" if n > 200 else "")]
    text = (f"系統易用性量表（SUS）平均 {f2(mean)} 分（*SD* = {f2(sd)}，*n* = {n}，95% CI [{f2(mean - half)}, {f2(mean + half)}]）。")
    if t is not None:
        text += f"與基準 68 分相比的差異{'達' if pv < .05 else '未達'}顯著，*t*({n - 1}) = {f2(t)}，{pt(pv)}。"
    return result(tables, [figure], checks, text,
                  {"mean": mean, "sd": sd, "median": float(np.median(scores)), "ci_low": mean - half, "ci_high": mean + half,
                   "t": t, "p": pv, "n": n, "alpha": alpha, "scores": scores.tolist()})
