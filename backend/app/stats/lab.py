"""實驗與測量：曲線擬合、多因子 ANOVA、ROC、Bland–Altman、等效性、存活分析、次數迴歸、配對類別、隨機分組。"""
from __future__ import annotations

import re
from itertools import combinations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats as st
from scipy.optimize import curve_fit
from scipy.special import expit
from statsmodels.stats.contingency_tables import cochrans_q, mcnemar
from statsmodels.stats.proportion import proportion_confint

from .base import AnalysisError, check, complete, f2, fdf, fp, nz, par, pt, register, result, table
from .compare import _groups, _levene
from .data import label_of
from .descriptive import normality, vif_check, vif_values
from .design import _adjust, _effect, _levels, _line

GROUP = "實驗與測量"
SEP = r"[,，、;；]"


def _g(x) -> str:
    """量綱不固定的數值（參數、偵測極限）用有效位數呈現。"""
    return "—" if x is None or not np.isfinite(x) else f"{float(x):.4g}"


def _match(s: pd.Series, value, label: str) -> np.ndarray:
    """欄位中哪些列等於使用者填的類別（1 與 1.0 視為相同）。"""
    text = str(value).strip()
    hit = s.map(label_of).to_numpy() == text
    if not hit.any() and pd.api.types.is_numeric_dtype(s):
        try:
            hit = s.to_numpy(float) == float(text)
        except ValueError:
            pass
    if not hit.any():
        names = "、".join(label_of(v) for v in list(s.dropna().unique())[:10])
        raise AnalysisError(f"「{label}」填的「{text}」在資料中找不到，可填的值有：{names}。")
    return hit


def _different(*cols):
    used = [c for c in cols if c]
    if len(set(used)) < len(used):
        raise AnalysisError("同一個欄位不能同時擔任兩種角色，請分別選不同欄位。")


# ── 曲線擬合 ──────────────────────────────────────────────────────────
MODELS = {"linear": "直線（校正曲線）", "quadratic": "二次曲線", "exponential": "指數", "power": "冪次",
          "michaelis": "Michaelis–Menten（飽和曲線）", "logistic4": "四參數邏輯斯（劑量反應）"}
EQUATION = {"linear": "y = a + b·x", "quadratic": "y = a + b·x + c·x²", "exponential": "y = a·exp(b·x)",
            "power": "y = a·x^b", "michaelis": "y = Vmax·x / (Km + x)",
            "logistic4": "y = 下限端 + (上限端 − 下限端) / (1 + (EC50/x)^斜率)"}
NAMES = {"linear": ["a（截距）", "b（斜率）"], "quadratic": ["a（截距）", "b（一次項）", "c（二次項）"],
         "exponential": ["a", "b"], "power": ["a", "b"], "michaelis": ["Vmax", "Km"],
         "logistic4": ["x 趨近 0 時的 y", "x 很大時的 y", "EC50", "斜率因子"]}


def _curve(model):
    if model == "exponential":
        return lambda x, a, b: a * np.exp(np.clip(b * x, -700, 700))
    if model == "power":
        return lambda x, a, b: a * np.power(x, np.clip(b, -50, 50))
    if model == "michaelis":
        return lambda x, v, k: v * x / (k + x)
    return lambda x, lo, hi, lc, b: lo + (hi - lo) * expit(b * (np.log(np.maximum(x, 1e-300)) - lc))


def _starts(model, x, y) -> list:
    ymax = float(y[np.argmax(np.abs(y))]) or 1.0
    if model == "exponential":
        out = [(float(np.mean(y)) or 1.0, 0.0), (float(y[np.argmin(x)]) or 1.0, 1 / (np.ptp(x) or 1))]
        if (y > 0).all():
            b, a = np.polyfit(x, np.log(y), 1)
            out.insert(0, (float(np.exp(a)), float(b)))
        return out
    if model == "power":
        out = [(float(np.mean(y)) or 1.0, 1.0), (float(np.mean(y)) or 1.0, -1.0)]
        if (y > 0).all():
            b, a = np.polyfit(np.log(x), np.log(y), 1)
            out.insert(0, (float(np.exp(a)), float(b)))
        return out
    if model == "michaelis":
        mid = float(np.median(x[x > 0]))
        return [(ymax, mid), (ymax * 2, mid * 3), (ymax, mid / 5)]
    lo, hi = float(y[np.argmin(x)]), float(y[np.argmax(x)])
    mid = float(np.log(np.median(x[x > 0])))
    return [(lo, hi, mid, b) for b in (1.0, 2.0, 4.0, 0.5)]


def _fit_nonlinear(model, x, y):
    f, best = _curve(model), None
    for p0 in _starts(model, x, y):
        try:
            est, cov = curve_fit(f, x, y, p0=p0, maxfev=5000)
        except (RuntimeError, ValueError, TypeError, FloatingPointError, OverflowError):
            continue
        e = y - f(x, *est)
        sse = float(e @ e)
        if np.isfinite(sse) and np.isfinite(est).all() and (best is None or sse < best[0] - 1e-12):
            best = (sse, est, cov)
    if best is None:
        raise AnalysisError(f"「{MODELS[model]}」沒有收斂，找不到合適的曲線。請確認資料形狀是否符合這個模型、x 的範圍是否夠廣，或改選其他模型。")
    _, est, cov = best
    if not np.isfinite(cov).all() or (np.diag(cov) < 0).any():
        raise AnalysisError(f"「{MODELS[model]}」的參數無法穩定估計（資料不足以決定曲線形狀）。請增加不同濃度／條件的測量點，或改選較簡單的模型。")
    return est, cov, f


def _runs(resid_by_x: np.ndarray) -> float | None:
    """Wald–Wolfowitz 連串檢定（單尾：殘差正負號是否成群出現）。"""
    s = resid_by_x[np.abs(resid_by_x) > 0] > 0
    n1, n2 = int(s.sum()), int((~s).sum())
    n = n1 + n2
    if n < 8 or not n1 or not n2:
        return None
    runs = 1 + int((s[1:] != s[:-1]).sum())
    mu = 2 * n1 * n2 / n + 1
    var = (mu - 1) * (mu - 2) / (n - 1)
    return float(st.norm.cdf((runs - mu + .5) / np.sqrt(var))) if var > 0 else None


@register("curve_fit", "曲線擬合與校正曲線", GROUP, "直線、二次、指數、冪次、飽和與劑量反應曲線；含參數信賴區間、殘差檢查與偵測極限",
          [par("x", "自變數 x（濃度、時間、劑量）", "column", numeric_only=True),
           par("y", "測量值 y（反應、訊號）", "column", numeric_only=True),
           par("model", "曲線形狀", "select", False, "linear", list(MODELS.items()))])
def curve_fit_(df, p):
    xc, yc, model = p["x"], p["y"], p["model"]
    _different(xc, yc)
    k = len(NAMES[model])
    d, note = complete(df, [xc, yc], k + 1)
    x, y = d[xc].to_numpy(float), d[yc].to_numpy(float)
    n = len(x)
    if len(np.unique(x)) < max(k, 3 if model != "linear" else 2):
        raise AnalysisError(f"這個模型至少需要 {max(k, 3)} 個不同的 x 值。")
    if model == "power" and (x <= 0).any():
        raise AnalysisError("冪次模型的 x 必須全部大於 0。")
    if model in ("michaelis", "logistic4") and (x < 0).any():
        raise AnalysisError(f"「{MODELS[model]}」的 x（濃度／劑量）不可以是負數。")
    tcrit = float(st.t.ppf(.975, n - k))
    if model in ("linear", "quadratic"):
        A = np.column_stack([x ** i for i in range(k)])
        est, _, rank, _ = np.linalg.lstsq(A, y, rcond=None)
        if rank < k:
            raise AnalysisError("x 值的變化不足，無法估計這條曲線。")
        f = lambda v, *b: sum(c * v ** i for i, c in enumerate(b))
        e = y - A @ est
        cov = np.linalg.pinv(A.T @ A) * float(e @ e) / (n - k)
    else:
        est, cov, f = _fit_nonlinear(model, x, y)
        if model == "logistic4" and est[3] < 0:  # 固定斜率為正，兩端對調即為同一條曲線
            order = [1, 0, 2, 3]
            sign = np.diag([1, 1, 1, -1])
            est = est[order] * np.array([1, 1, 1, -1])
            cov = sign @ cov[np.ix_(order, order)] @ sign
        e = y - f(x, *est)
    sse, sst = float(e @ e), float(((y - y.mean()) ** 2).sum())
    if sse <= 1e-20 * sst:
        e, sse = np.zeros(n), 0.0
    r2 = 1 - sse / sst
    sigma = float(np.sqrt(sse / (n - k)))
    se = np.sqrt(np.diag(cov))
    params, rows = {}, []
    for i, name in enumerate(NAMES[model]):
        v, s_, lo, hi = float(est[i]), float(se[i]), float(est[i] - tcrit * se[i]), float(est[i] + tcrit * se[i])
        if model == "logistic4" and i == 2:  # 以 ln(EC50) 估計，再轉回原單位
            c = float(np.exp(v))
            v, s_, lo, hi = c, c * s_, float(np.exp(lo)), float(np.exp(hi))
        params[name] = {"estimate": v, "se": s_, "ci_low": lo, "ci_high": hi}
        rows.append({"p": name, "b": _g(v), "se": _g(s_), "ci": f"[{_g(lo)}, {_g(hi)}]"})
    norm = normality(e)
    checks = [check("殘差常態性", norm[0], norm[3], "" if norm[0] == "pass" else "信賴區間需保守解讀，請看殘差圖是否有離群點。")]
    order = np.argsort(x, kind="stable")
    pr = _runs(e[order])
    bad = pr is not None and pr < .05
    checks.append(check("殘差規律", "warn" if bad else "pass",
                        "點數少於 8，請直接看殘差圖" if pr is None else f"連串檢定 {pt(pr)}",
                        "殘差正負號成群出現，曲線形狀可能不對，請試其他模型。" if bad else ""))
    if sse and len(np.unique(np.abs(e))) > 1:
        rho, ps = st.spearmanr(x, np.abs(e))
        bad = bool(ps < .05)
        checks.append(check("殘差離散程度", "warn" if bad else "pass", f"|殘差| 與 x 的等級相關 {nz(rho)}，{pt(ps)}",
                            "誤差大小隨 x 改變，可考慮加權迴歸或資料轉換。" if bad else ""))
    if model not in ("linear", "quadratic"):
        loose = [name for name, v in params.items() if v["se"] > abs(v["estimate"])]
        if r2 < .5 or loose:
            checks.append(check("曲線可信度", "warn", f"*R*² = {nz(r2)}" + (f"；{'、'.join(loose)} 的誤差比估計值還大" if loose else ""),
                                "資料看不出這個形狀，參數不宜直接使用；請增加涵蓋範圍或改用其他模型。"))
    if model == "logistic4" and not x[x > 0].min() <= params["EC50"]["estimate"] <= x.max():
        checks.append(check("EC50 位置", "warn", "EC50 落在測量的 x 範圍之外", "這是外插值，請補測更廣的濃度範圍。"))
    tables = [table(f"參數估計（{MODELS[model]}）", [("p", "參數"), ("b", "估計值"), ("se", "SE", 1), ("ci", "95% CI")], rows,
                    f"{note} 模型：{EQUATION[model]}。最小平方法；CI 以 t({n - k}) 計算。"
                    + ("EC50 以自然對數估計後轉回，SE 為 delta 法近似。" if model == "logistic4" else "")),
              table("配適度", [("n", "n", 1), ("r2", "R²", 1), ("s", "殘差標準差 σ")],
                    [{"n": str(n), "r2": nz(r2, 4), "s": _g(sigma)}],
                    "" if model in ("linear", "quadratic") else "非線性模型的 R² 僅供描述參考。")]
    lod = loq = None
    if model == "linear":
        slope = abs(float(est[1]))
        if slope > 0:
            lod, loq = 3.3 * sigma / slope, 10 * sigma / slope
        tables.append(table("偵測極限與定量極限", [("m", "指標"), ("v", "數值（x 的單位）")],
                            [{"m": "LOD", "v": _g(lod)}, {"m": "LOQ", "v": _g(loq)}],
                            "LOD = 3.3σ/|斜率|，LOQ = 10σ/|斜率|；σ 為迴歸殘差標準差。"))
        if params["b（斜率）"]["ci_low"] <= 0 <= params["b（斜率）"]["ci_high"]:
            checks.append(check("斜率", "fail", "斜率的信賴區間包含 0", "訊號沒有隨 x 穩定改變，不適合當校正曲線，LOD／LOQ 沒有意義。"))
    lo_x, hi_x = float(x.min()), float(x.max())
    grid = np.linspace(lo_x, hi_x, 100)
    fitted = f(x, *(np.r_[est]))
    figures = [{"type": "scatter", "title": "實測值與擬合曲線", "xLabel": xc, "yLabel": yc,
                "data": [{"x": a, "y": b} for a, b in zip(x, y)],
                "line": [{"x": a, "y": b} for a, b in zip(grid, f(grid, *est))]},
               {"type": "scatter", "title": "殘差圖", "xLabel": "擬合值", "yLabel": "殘差",
                "data": [{"x": a, "y": b} for a, b in zip(fitted, e)],
                "line": [{"x": float(np.min(fitted)), "y": 0}, {"x": float(np.max(fitted)), "y": 0}]}]
    text = (f"以{MODELS[model]}模型（{EQUATION[model]}）擬合{yc}與{xc}之關係（*n* = {n}），*R*² = {nz(r2, 4)}，殘差標準差 = {_g(sigma)}。"
            + "；".join(f"{name} = {_g(v['estimate'])}，95% CI [{_g(v['ci_low'])}, {_g(v['ci_high'])}]" for name, v in params.items()) + "。")
    if lod is not None:
        text += f"依 3.3σ/斜率與 10σ/斜率（σ 為殘差標準差）估計，LOD = {_g(lod)}，LOQ = {_g(loq)}。"
    return result(tables, figures, checks, text,
                  {"model": model, "params": params, "r2": r2, "sigma": sigma, "n": n, "lod": lod, "loq": loq,
                   "x_min": lo_x, "x_max": hi_x})


# ── 多因子 ANOVA ──────────────────────────────────────────────────────
@register("factorial_anova", "多因子變異數分析", GROUP, "2 至 4 個因子的主要效果與交互作用（型 III 平方和、偏 η²）",
          [par("dv", "依變項（測量結果）", "column", numeric_only=True),
           par("factors", "因子（2–4 個）", "columns"),
           par("interaction", "包含交互作用", "boolean", False, True)])
def factorial_anova(df, p):
    dv, factors, inter = p["dv"], p["factors"], p["interaction"] is not False
    if not 2 <= len(factors) <= 4:
        raise AnalysisError("因子請選 2 到 4 個。")
    if dv in factors:
        raise AnalysisError("依變項不可同時是因子。")
    d, note = complete(df, [dv, *factors], 6, varying=[dv])
    y = d[dv].to_numpy(float)
    n = len(y)
    codes, levels = zip(*[_levels(d[c], c) for c in factors])
    shape = tuple(map(len, levels))
    if np.prod(shape) > 200:
        raise AnalysisError("因子組合超過 200 格，請合併類別或減少因子。")
    index = [np.array([lv.index(v) for v in c]) for c, lv in zip(codes, levels)]
    cell = np.ravel_multi_index(index, shape)
    count = np.bincount(cell, minlength=int(np.prod(shape)))
    empty = ["、".join(f"{c}={lv[i]}" for c, lv, i in zip(factors, levels, np.unravel_index(j, shape)))
             for j in np.flatnonzero(count == 0)]
    if empty and inter:
        raise AnalysisError(f"缺格：下列 {len(empty)} 種組合沒有任何資料：{'；'.join(empty[:6])}。"
                            "含交互作用時每一格都要有資料，請合併類別，或取消「包含交互作用」。")
    main = [_effect(c, lv) for c, lv in zip(codes, levels)]
    terms = []
    for r in range(1, len(factors) + 1 if inter else 2):
        for combo in combinations(range(len(factors)), r):
            M = main[combo[0]]
            for i in combo[1:]:
                M = np.column_stack([M[:, a] * main[i][:, b] for a in range(M.shape[1]) for b in range(main[i].shape[1])])
            terms.append((" × ".join(factors[i] for i in combo), M))
    one = np.ones((n, 1))
    full = np.column_stack([one, *[m for _, m in terms]])
    rank = int(np.linalg.matrix_rank(full))
    if rank < full.shape[1]:
        raise AnalysisError("缺格使部分效果無法分開估計，請合併類別或減少因子。")

    def sse_of(X):
        e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
        return float(e @ e), e

    sse, resid = sse_of(full)
    dfe = n - rank
    if dfe <= 0 or sse <= 1e-10 * max(((y - y.mean()) ** 2).sum(), 1):
        raise AnalysisError("沒有剩下可估計誤差的資料（每一格需要重複測量），請增加樣本或取消交互作用。")
    mse = sse / dfe
    effects, rows = {}, []
    for i, (name, M) in enumerate(terms):
        ss = sse_of(np.column_stack([one, *[m for j, (_, m) in enumerate(terms) if j != i]]))[0] - sse
        df1 = M.shape[1]
        F = ss / df1 / mse
        effects[name] = {"ss": ss, "df": df1, "F": F, "p": float(st.f.sf(F, df1, dfe)), "partial_eta2": ss / (ss + sse),
                         "order": name.count(" × ") + 1}
        rows.append({"src": name, "ss": f2(ss), "df": str(df1), "ms": f2(ss / df1), "f": f2(F),
                     "p": fp(effects[name]["p"]), "es": nz(effects[name]["partial_eta2"])})
    rows.append({"src": "誤差", "ss": f2(sse), "df": str(dfe), "ms": f2(mse), "f": "", "p": "", "es": ""})
    cells = [y[cell == j] for j in range(len(count))]
    means = np.array([x.mean() if len(x) else np.nan for x in cells])
    desc = [{"c": "、".join(levels[a][i] for a, i in enumerate(np.unravel_index(j, shape))), "n": str(len(x)),
             "m": f2(means[j]), "sd": f2(x.std(ddof=1)) if len(x) > 1 else "—"} for j, x in enumerate(cells)]
    checks = []
    repeated = [(str(j), x) for j, x in enumerate(cells) if len(x) > 1]
    if len(repeated) > 1:
        lw, lp = _levene(repeated)
        checks.append(check("變異數同質性", "warn" if lp < .05 else "pass", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                            "各組合離散程度不同，結果需保守解讀。" if lp < .05 else ""))
    norm = normality(resid)
    checks.append(check("殘差常態性", norm[0], norm[3], "" if norm[0] == "pass" else "殘差偏離常態，樣本少時需保守解讀。"))
    if count[count > 0].min() < 2:
        checks.append(check("每格筆數", "warn", "有些組合只有 1 筆資料", "該格的平均很不穩定，建議每格至少 2–3 筆。"))
    if empty:
        checks.append(check("缺格", "warn", f"{len(empty)} 種組合沒有資料", "僅估計主要效果，並假設因子之間不互相影響。"))
    cube = means.reshape(shape)
    rest = tuple(range(2, len(shape)))
    M2 = np.array([[np.nanmean(cube[a, b]) if np.isfinite(cube[a, b]).any() else np.nan for b in range(shape[1])]
                   for a in range(shape[0])]) if rest else cube
    figure = _line(f"{dv}平均數（{factors[0]} × {factors[1]}）", levels[0], {b: M2[:, j] for j, b in enumerate(levels[1])})
    say = [f"{name}{'達' if e['p'] < .05 else '未達'}顯著，*F*({e['df']}, {dfe}) = {f2(e['F'])}，{pt(e['p'])}，偏 η² = {nz(e['partial_eta2'])}"
           for name, e in effects.items()]
    text = f"以{'、'.join(factors)}對{dv}進行多因子變異數分析（型 III 平方和）。" + "；".join(say) + "。"
    if any(e["order"] > 1 and e["p"] < .05 for e in effects.values()):
        text += "交互作用顯著時，相關的主要效果不宜單獨解讀。"
    tables = [table("細格描述統計", [("c", "、".join(factors)), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1)], desc, note),
              table("多因子變異數分析摘要表", [("src", "來源"), ("ss", "SS", 1), ("df", "df", 1), ("ms", "MS", 1), ("f", "F", 1),
                                      ("p", "p", 1), ("es", "偏 η²")], rows, "型 III 平方和（和為零編碼）。")]
    return result(tables, [figure], checks, text, {"effects": effects, "df_error": dfe, "mse": mse, "n": n})


# ── ROC ───────────────────────────────────────────────────────────────
@register("roc", "ROC 曲線分析", GROUP, "檢查分數分辨兩類結果的能力：AUC、最佳切點、敏感度、特異度、PPV、NPV",
          [par("score", "檢測分數", "column", numeric_only=True),
           par("outcome", "實際結果（兩類）", "column"),
           par("positive", "哪個值代表陽性（有狀況）", "text", help="例如「有」「陽性」或 1。"),
           par("direction", "分數方向", "select", False, "higher",
               [("higher", "分數越高越可能是陽性"), ("lower", "分數越低越可能是陽性")])])
def roc(df, p):
    sc, oc = p["score"], p["outcome"]
    _different(sc, oc)
    d, note = complete(df, [sc, oc], 6)
    if d[oc].nunique() != 2:
        raise AnalysisError(f"「實際結果」要剛好兩類，目前 {d[oc].nunique()} 類；可先用「重新編碼」合併。")
    pos = _match(d[oc], p["positive"], "哪個值代表陽性")
    sign = 1 if p["direction"] == "higher" else -1
    s = d[sc].to_numpy(float) * sign
    m, n = int(pos.sum()), int((~pos).sum())
    if min(m, n) < 2:
        raise AnalysisError("陽性與陰性都至少要有 2 筆。")
    ranks = st.rankdata(s)
    v10 = (ranks[pos] - st.rankdata(s[pos])) / n
    v01 = 1 - (ranks[~pos] - st.rankdata(s[~pos])) / m
    auc = float(v10.mean())
    se = float(np.sqrt(v10.var(ddof=1) / m + v01.var(ddof=1) / n))
    lo, hi = max(0.0, auc - 1.959964 * se), min(1.0, auc + 1.959964 * se)
    pv = float(2 * st.norm.sf(abs(auc - .5) / se)) if se > 0 else None
    cuts = np.unique(s)[::-1]
    tpr = np.array([(s[pos] >= c).mean() for c in cuts])
    fpr = np.array([(s[~pos] >= c).mean() for c in cuts])
    best = int(np.argmax(tpr - fpr))
    c = cuts[best]
    tp, fn = int((s[pos] >= c).sum()), int((s[pos] < c).sum())
    fp_, tn = int((s[~pos] >= c).sum()), int((s[~pos] < c).sum())
    div = lambda a, b: a / b if b else None
    sens, spec, ppv, npv = tp / m, tn / n, div(tp, tp + fp_), div(tn, tn + fn)
    rule = f"{'≥' if sign > 0 else '≤'} {_g(c * sign)}"
    rows = []
    for name, a, b in (("敏感度", tp, m), ("特異度", tn, n), ("陽性預測值 PPV", tp, tp + fp_), ("陰性預測值 NPV", tn, tn + fn)):
        ci = proportion_confint(a, b, method="wilson") if b else (np.nan, np.nan)
        rows.append({"m": name, "v": nz(div(a, b), 3), "ci": f"[{nz(ci[0], 3)}, {nz(ci[1], 3)}]", "c": f"{a}/{b}"})
    checks = []
    if auc < .5:
        checks.append(check("分數方向", "fail", f"AUC = {nz(auc, 3)}，比亂猜還低", "請確認「分數方向」和「陽性值」有沒有選反。"))
    checks.append(check("陽性與陰性筆數", "pass" if min(m, n) >= 30 else "warn", f"陽性 {m} 筆、陰性 {n} 筆",
                        "" if min(m, n) >= 30 else "任一類少於 30 筆時，信賴區間的近似不太準。"))
    if se == 0:
        checks.append(check("完全分離", "warn", "兩類分數完全不重疊", "信賴區間無法反映不確定性，請用另一批資料驗證。"))
    checks.append(check("切點驗證", "warn", "最佳切點是從同一份資料挑出來的", "敏感度與特異度通常偏樂觀，需用另一批資料驗證。"))
    curve = [(0.0, 0.0), *zip(fpr, tpr)]
    figure = {"type": "scatter", "title": "ROC 曲線", "xLabel": "1 − 特異度", "yLabel": "敏感度",
              "data": [{"x": float(a), "y": float(b)} for a, b in curve], "line": [{"x": float(a), "y": float(b)} for a, b in curve]}
    text = (f"ROC 曲線分析顯示，{sc}辨別{oc}（陽性 = {p['positive']}，*n* = {m}；陰性 *n* = {n}）的曲線下面積 AUC = {nz(auc, 3)}，"
            f"95% CI [{nz(lo, 3)}, {nz(hi, 3)}]（DeLong 法）。依 Youden 指數，最佳切點為 {rule}，敏感度 = {nz(sens, 3)}、"
            f"特異度 = {nz(spec, 3)}、PPV = {nz(ppv, 3)}、NPV = {nz(npv, 3)}。")
    tables = [table("曲線下面積", [("auc", "AUC", 1), ("se", "SE", 1), ("ci", "95% CI"), ("p", "p（AUC = .5）")],
                    [{"auc": nz(auc, 3), "se": nz(se, 3), "ci": f"[{nz(lo, 3)}, {nz(hi, 3)}]", "p": fp(pv)}], f"{note} SE 與 CI 採 DeLong 法（常態近似）。"),
              table(f"最佳切點（判為陽性：{sc} {rule}）", [("m", "指標"), ("v", "數值"), ("ci", "95% CI"), ("c", "人數")], rows,
                    "Youden 指數最大處；比例的 CI 採 Wilson 法。PPV、NPV 會隨陽性比例改變，只適用於和本樣本比例相近的群體。")]
    return result(tables, [figure], checks, text,
                  {"auc": auc, "se": se, "ci_low": lo, "ci_high": hi, "p": pv, "cutoff": float(c * sign), "youden": sens + spec - 1,
                   "sensitivity": sens, "specificity": spec, "ppv": ppv, "npv": npv, "n_pos": m, "n_neg": n})


# ── Bland–Altman ──────────────────────────────────────────────────────
@register("method_agreement", "Bland–Altman 一致性分析", GROUP, "兩種測量方法量同一批對象，看差多少、能不能互相取代",
          [par("method_a", "方法一的測量值", "column", numeric_only=True),
           par("method_b", "方法二的測量值", "column", numeric_only=True)])
def method_agreement(df, p):
    a, b = p["method_a"], p["method_b"]
    _different(a, b)
    d, note = complete(df, [a, b], 5, varying=[])
    x, y = d[a].to_numpy(float), d[b].to_numpy(float)
    diff, avg = x - y, (x + y) / 2
    n = len(d)
    bias, sd = float(diff.mean()), float(diff.std(ddof=1))
    if not sd > 1e-12 * max(1, abs(bias)):
        raise AnalysisError("兩欄每一筆的差完全相同，無法估計一致界限；請確認沒有重複選到同一份數值。")
    t = float(st.t.ppf(.975, n - 1))
    se_b, se_l = sd / np.sqrt(n), sd * np.sqrt(1 / n + 1.96 ** 2 / (2 * (n - 1)))
    lower, upper = bias - 1.96 * sd, bias + 1.96 * sd
    rows = [{"m": name, "v": _g(v), "ci": f"[{_g(v - t * s)}, {_g(v + t * s)}]"}
            for name, v, s in (("平均差（偏差）", bias, se_b), ("95% 一致界限下限", lower, se_l), ("95% 一致界限上限", upper, se_l))]
    norm = normality(diff)
    checks = [check("差值常態性", norm[0], norm[3], "" if norm[0] == "pass" else "一致界限假設差值接近常態，請看圖上是否有離群點。")]
    slope = slope_p = None
    if np.ptp(avg) > 0:
        r = st.linregress(avg, diff)
        slope, slope_p = float(r.slope), float(r.pvalue)
        checks.append(check("比例偏差", "warn" if slope_p < .05 else "pass", f"差值對平均值的斜率 = {_g(slope)}，{pt(slope_p)}",
                            "差距會隨數值大小改變，單一組界限不適用；可考慮取對數或改用迴歸式界限。" if slope_p < .05 else ""))
    if n < 40:
        checks.append(check("樣本數", "warn", f"只有 {n} 對", "一致界限的信賴區間很寬，常見建議至少 40 對。"))
    x0, x1 = float(avg.min()), float(avg.max())
    line = []
    for v in (bias, upper, lower):
        line += [{"x": x0, "y": v}, {"x": x1, "y": v}, {"x": x1, "y": None}]
    figure = {"type": "scatter", "title": "Bland–Altman 圖（三條橫線：上限、平均差、下限）", "xLabel": "兩法平均", "yLabel": f"{a} − {b}",
              "data": [{"x": u, "y": v} for u, v in zip(avg, diff)], "line": line[:-1]}
    text = (f"以 Bland–Altman 法比較{a}與{b}（*n* = {n}），平均差（{a} − {b}）= {_g(bias)}，"
            f"95% CI [{_g(bias - t * se_b)}, {_g(bias + t * se_b)}]；95% 一致界限為 {_g(lower)} 至 {_g(upper)}。"
            + (f"比例偏差{'達' if slope_p < .05 else '未達'}顯著（{pt(slope_p)}）。" if slope_p is not None else ""))
    return result([table("一致性摘要", [("m", "指標"), ("v", "數值"), ("ci", "95% CI")], rows,
                         f"{note} 一致界限 = 平均差 ± 1.96 SD（SD = {_g(sd)}）；界限的 SE 依 Bland 與 Altman (1999) 近似。"
                         "能不能互相取代，要看界限是否落在專業上可接受的誤差內。")],
                  [figure], checks, text,
                  {"bias": bias, "sd": sd, "loa_low": lower, "loa_high": upper, "bias_ci": [bias - t * se_b, bias + t * se_b],
                   "loa_low_ci": [lower - t * se_l, lower + t * se_l], "loa_high_ci": [upper - t * se_l, upper + t * se_l],
                   "slope": slope, "slope_p": slope_p, "n": n})


# ── 等效性（TOST）────────────────────────────────────────────────────
@register("equivalence", "等效性檢定（TOST）", GROUP, "想證明兩組（或前後）的差距小到可以忽略時使用",
          [par("design", "資料型態", "select", False, "independent", [("independent", "兩組不同的人"), ("paired", "同一批人測兩次")]),
           par("dv", "分數（兩組時填）", "column", False, numeric_only=True),
           par("group", "分組欄（兩組時填）", "column", False),
           par("group_a", "第一組（剛好兩組可不填）", "text", False),
           par("group_b", "第二組（剛好兩組可不填）", "text", False),
           par("pre", "第一次分數（同一批人時填）", "column", False, numeric_only=True),
           par("post", "第二次分數（同一批人時填）", "column", False, numeric_only=True),
           par("low", "可接受差距的下限", "number", help="例如 -5：差距低於這個值就不算相等。必須在看結果之前決定。"),
           par("high", "可接受差距的上限", "number", help="例如 5。")])
def equivalence(df, p):
    low, high = p["low"], p["high"]
    if not low < high:
        raise AnalysisError("下限必須小於上限（例如下限 -5、上限 5）。")
    if p["design"] == "paired":
        pre, post = p["pre"], p["post"]
        if not pre or not post:
            raise AnalysisError("同一批人測兩次時，請選「第一次分數」和「第二次分數」兩欄。")
        _different(pre, post)
        d, note = complete(df, [pre, post], 3, varying=[])
        diff = (d[post] - d[pre]).to_numpy(float)
        md, se, dof = float(diff.mean()), float(diff.std(ddof=1) / np.sqrt(len(diff))), len(diff) - 1
        label, n = f"{post} − {pre}", len(diff)
    else:
        if not p["dv"] or not p["group"]:
            raise AnalysisError("兩組比較時，請選「分數」和「分組欄」。")
        _, _, parts, note = _groups(df, {"dv": p["dv"], "group": p["group"], "group_a": p["group_a"], "group_b": p["group_b"]}, two=True)
        (na, a), (nb, b) = parts
        va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
        md, se = float(a.mean() - b.mean()), float(np.sqrt(va + vb))
        dof = float((va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))) if se > 0 else 1
        label, n = f"{na} − {nb}", len(a) + len(b)
    if not se > 0:
        raise AnalysisError("差距沒有任何變異，無法檢定。")
    t1, t2 = (md - low) / se, (md - high) / se
    p1, p2 = float(st.t.sf(t1, dof)), float(st.t.cdf(t2, dof))
    pv = max(p1, p2)
    half = float(st.t.ppf(.95, dof)) * se
    lo, hi = md - half, md + half
    ordinary = float(2 * st.t.sf(abs(md / se), dof))
    eq = pv < .05
    checks = []
    if not low < 0 < high:
        checks.append(check("界限設定", "warn", "界限沒有包含 0", "一般等效界限會跨過 0，請確認填寫是否正確。"))
    if n < 30:
        checks.append(check("樣本數", "warn", f"只有 {n} 筆", "人數少時信賴區間很寬，很難得到等效的結論。"))
    text = (f"以雙單尾檢定（TOST）檢驗{label}是否落在 [{_g(low)}, {_g(high)}] 之內。平均差 = {f2(md)}，90% CI [{f2(lo)}, {f2(hi)}]；"
            f"下界檢定 *t*({fdf(dof)}) = {f2(t1)}，{pt(p1)}；上界檢定 *t*({fdf(dof)}) = {f2(t2)}，{pt(p2)}。"
            + ("兩者皆顯著，可宣告在所設界限內等效。" if eq else "未能同時拒絕兩個虛無假設，不能宣告等效。"))
    tables = [table("雙單尾檢定", [("s", "檢定"), ("t", "t", 1), ("df", "df", 1), ("p", "p", 1)],
                    [{"s": f"差距 > 下限 {_g(low)}", "t": f2(t1), "df": fdf(dof), "p": fp(p1)},
                     {"s": f"差距 < 上限 {_g(high)}", "t": f2(t2), "df": fdf(dof), "p": fp(p2)}],
                    f"{note}" + ("" if p["design"] == "paired" else " 兩組採 Welch 法（不假設變異相等）。")),
              table("差距估計", [("c", "比較"), ("md", "平均差"), ("ci", "90% CI"), ("p", "一般差異檢定 p")],
                    [{"c": label, "md": f2(md), "ci": f"[{f2(lo)}, {f2(hi)}]", "p": fp(ordinary)}],
                    "90% CI 完全落在界限內，等同於 TOST 在 α = .05 通過。")]
    figure = {"type": "forest", "title": "平均差的 90% CI 與可接受界限（虛線）", "null": 0, "log": False, "refs": [low, high],
              "xLabel": label, "rows": [{"label": "平均差", "est": md, "low": lo, "high": hi}]}
    return result(tables, [figure], checks, text,
                  {"mean_diff": md, "ci_low": lo, "ci_high": hi, "p_lower": p1, "p_upper": p2, "p": pv, "equivalent": eq,
                   "low": low, "high": high, "p_difference": ordinary, "df": dof, "n": n})


# ── 存活分析 ──────────────────────────────────────────────────────────
def _km(t: np.ndarray, e: np.ndarray) -> list[tuple]:
    """回傳每個時間點 (時間, 存活率, CI 下限, CI 上限)；CI 用 log-log 轉換的 Greenwood 公式。"""
    s, var, out = 1.0, 0.0, []
    for u in np.unique(t):
        risk, d = int((t >= u).sum()), int(((t == u) & e).sum())
        if d:
            s *= 1 - d / risk
            var += d / (risk * (risk - d)) if risk > d else 0.0
        lo = hi = s
        if 0 < s < 1:
            se = np.sqrt(var) / abs(np.log(s))
            lo, hi = s ** np.exp(1.959964 * se), s ** np.exp(-1.959964 * se)
        out.append((float(u), float(s), float(lo), float(hi)))
    return out


def _median(curve, i) -> float | None:
    return next((row[0] for row in curve if row[i] <= .5 + 1e-12), None)


@register("survival", "存活分析", GROUP, "分析「多久之後發生某件事」：Kaplan–Meier、log-rank 與 Cox 風險比",
          [par("time", "追蹤時間", "column", numeric_only=True),
           par("event", "有沒有發生事件", "column"),
           par("event_value", "哪個值代表「發生了」", "text", True, "1", help="例如 1、死亡、復發；其他值視為追蹤結束時還沒發生（設限）。"),
           par("group", "分組欄", "column", False)])
def survival(df, p):
    tc, ec, group = p["time"], p["event"], p["group"]
    _different(tc, ec, group)
    d, note = complete(df, [tc, ec] + ([group] if group else []), 5, varying=[])
    t = d[tc].to_numpy(float)
    if (t < 0).any():
        raise AnalysisError("追蹤時間不可以是負數。")
    e = _match(d[ec], p["event_value"], "哪個值代表發生了")
    if group:
        codes, G = _levels(d[group], group)
    else:
        codes, G = np.repeat("整體", len(d)), ["整體"]
    curves, rows, groups = {}, [], {}
    for g in G:
        m = codes == g
        curve = curves[g] = _km(t[m], e[m])
        med, lo, hi = _median(curve, 1), _median(curve, 2), _median(curve, 3)
        groups[g] = {"n": int(m.sum()), "events": int(e[m].sum()), "median": med, "median_low": lo, "median_high": hi}
        show = lambda v: "未達到" if v is None else _g(v)
        rows.append({"g": g, "n": str(int(m.sum())), "d": str(int(e[m].sum())), "c": str(int((~e[m]).sum())),
                     "med": show(med), "ci": f"[{show(lo)}, {show(hi)}]"})
    tables = [table("Kaplan–Meier 摘要", [("g", "組別"), ("n", "n", 1), ("d", "事件數"), ("c", "設限數"), ("med", "中位存活時間"), ("ci", "95% CI")],
                    rows, f"{note} 中位存活時間為存活率降到 50% 以下的最早時間；CI 依 log-log 轉換界線推得。")]
    checks = []
    if d[ec].nunique() > 2:
        checks.append(check("事件欄的值", "warn", "事件欄超過兩種值", f"只有「{p['event_value']}」算發生，其他全部視為設限；若有競爭事件需另行處理。"))
    n_events = int(e.sum())
    checks.append(check("事件數", "pass" if n_events >= 10 * max(1, len(G) - 1) else "warn", f"共 {n_events} 件事件",
                        "" if n_events >= 10 * max(1, len(G) - 1) else "事件太少，估計很不穩定（常見建議每個比較至少 10 件）。"))
    logrank = None
    hr = {}
    if group:
        g_index = np.array([G.index(v) for v in codes])
        chi, pv = sm.duration.survdiff(t, e.astype(float), g_index)
        logrank = {"chi2": float(chi), "df": len(G) - 1, "p": float(pv)}
        tables.append(table("Log-rank 檢定", [("chi", "χ²", 1), ("df", "df", 1), ("p", "p", 1)],
                            [{"chi": f2(chi), "df": str(len(G) - 1), "p": fp(pv)}]))
        if all(groups[g]["events"] for g in G):
            X = np.column_stack([(codes == g).astype(float) for g in G[1:]])
            fit = sm.PHReg(t, X, status=e.astype(int), ties="efron").fit()
            b, se = np.asarray(fit.params), np.asarray(fit.bse)
            if np.isfinite(se).all() and (np.abs(b) < 15).all():
                hr_rows = []
                for i, g in enumerate(G[1:]):
                    q = float(2 * st.norm.sf(abs(b[i] / se[i])))
                    hr[g] = {"hr": float(np.exp(b[i])), "ci_low": float(np.exp(b[i] - 1.959964 * se[i])),
                             "ci_high": float(np.exp(b[i] + 1.959964 * se[i])), "p": q, "reference": G[0]}
                    hr_rows.append({"g": f"{g}（對 {G[0]}）", "hr": f2(hr[g]["hr"]),
                                    "ci": f"[{f2(hr[g]['ci_low'])}, {f2(hr[g]['ci_high'])}]", "p": fp(q)})
                tables.append(table("Cox 迴歸風險比", [("g", "比較"), ("hr", "HR", 1), ("ci", "95% CI"), ("p", "p", 1)], hr_rows,
                                    "同分事件以 Efron 法處理；未調整其他變項。"))
                if n_events >= 10:
                    res = np.asarray(fit.schoenfeld_residuals, float)
                    ps = []
                    for i in range(X.shape[1]):
                        m = np.isfinite(res[:, i])
                        if m.sum() > 3 and np.ptp(res[m, i]) > 0 and np.ptp(t[m]) > 0:
                            ps.append(float(st.spearmanr(t[m], res[m, i]).pvalue))
                    if ps:
                        bad = min(ps) < .05
                        checks.append(check("比例風險假設", "warn" if bad else "pass",
                                            f"Schoenfeld 殘差與時間的相關（簡易檢查）最小 {pt(min(ps))}",
                                            "組間風險比可能隨時間改變，單一 HR 不足以描述；請看存活曲線是否交叉。" if bad else ""))
        if not hr:
            checks.append(check("Cox 迴歸", "warn", "有組別沒有任何事件或分得太開，風險比估不出來", "請以存活曲線與 log-rank 結果描述。"))
    # 階梯線：每個事件時間放兩個點（下降前、下降後）
    last = {g: curves[g][-1][0] for g in G}
    times = sorted({0.0, *t[e].tolist(), *last.values()})
    at = lambda g, u, strict: next((row[1] for row in reversed(curves[g]) if (row[0] < u if strict else row[0] <= u)), 1.0)
    data = [{"name": u, **{g: (at(g, u, strict) if u <= last[g] else None) for g in G}} for u in times for strict in (True, False)]
    figure = {"type": "line", "title": "Kaplan–Meier 存活曲線（橫軸：追蹤時間；縱軸：尚未發生事件的比例）", "x": "name", "series": G,
              "data": data, "numeric": True}
    say = lambda g: f"{g} 中位存活時間 = {'未達到' if groups[g]['median'] is None else _g(groups[g]['median'])}（事件 {groups[g]['events']}／{groups[g]['n']}）"
    text = f"以 Kaplan–Meier 法分析{tc}至事件發生的時間。" + "；".join(say(g) for g in G) + "。"
    if logrank:
        text += f"Log-rank 檢定顯示各組存活曲線的差異{'達' if logrank['p'] < .05 else '未達'}顯著，χ²({logrank['df']}) = {f2(logrank['chi2'])}，{pt(logrank['p'])}。"
    if hr:
        text += "Cox 迴歸：" + "；".join(f"{g}相對於{v['reference']}的 HR = {f2(v['hr'])}，95% CI [{f2(v['ci_low'])}, {f2(v['ci_high'])}]，{pt(v['p'])}"
                                     for g, v in hr.items()) + "。"
    return result(tables, [figure], checks, text, {"groups": groups, "logrank": logrank, "hr": hr, "n": len(d), "events": n_events})


# ── 次數迴歸 ──────────────────────────────────────────────────────────
@register("count_regression", "次數迴歸（Poisson／負二項）", GROUP, "結果是「發生幾次」時使用；可校正觀察時間長短，輸出 IRR",
          [par("dv", "次數欄", "column", numeric_only=True),
           par("predictors", "預測變項", "columns", help="文字欄會自動轉成虛擬變項；數字欄一律當連續分數。"),
           par("model", "模型", "select", False, "auto", [("auto", "自動判斷"), ("poisson", "Poisson"), ("negbin", "負二項")]),
           par("exposure", "觀察量（時間、人日…）", "column", False, numeric_only=True)])
def count_regression(df, p):
    dv, preds, exposure = p["dv"], p["predictors"], p["exposure"]
    if dv in preds or (exposure and (exposure == dv or exposure in preds)):
        raise AnalysisError("次數欄、預測變項與觀察量必須是不同欄位。")
    d, note = complete(df, [dv, *preds] + ([exposure] if exposure else []), len(preds) + 10, varying=[dv, *preds])
    y = d[dv].to_numpy(float)
    if (y < 0).any() or (y != np.round(y)).any():
        raise AnalysisError("次數欄只能是 0、1、2…這樣的整數。")
    offset = None
    if exposure:
        ex = d[exposure].to_numpy(float)
        if (ex <= 0).any():
            raise AnalysisError("觀察量必須全部大於 0。")
        offset = np.log(ex)
    X = {}
    for c in preds:
        if pd.api.types.is_numeric_dtype(d[c]):
            X[c] = d[c].to_numpy(float)
            continue
        codes, levels = _levels(d[c], c, 15)
        for lv in levels[1:]:
            X[f"{c}：{lv}（對 {levels[0]}）"] = (codes == lv).astype(float)
    X = pd.DataFrame(X, index=d.index)
    A = np.column_stack([np.ones(len(X)), X.to_numpy()])
    if np.linalg.matrix_rank(A) < A.shape[1]:
        raise AnalysisError("預測變項之間完全重複，請移除重複的欄位。")
    failed = AnalysisError("模型估不出來。常見原因是某一類別的次數全部是 0，或變項尺度差太多；請合併類別、移除該變項或先標準化。")
    try:
        pois = sm.GLM(y, A, family=sm.families.Poisson(), offset=offset).fit(maxiter=100)
    except Exception as err:  # 各版本 statsmodels 例外型別不一
        raise failed from err
    dispersion = float(pois.pearson_chi2 / pois.df_resid)
    nb = None
    try:
        model = sm.NegativeBinomial(y, A, offset=offset)
        start = np.r_[pois.params, max((dispersion - 1) / max(y.mean(), .1), .1)]
        first = model.fit(start_params=start, method="bfgs", maxiter=500, disp=0)
        fit_ = model.fit(start_params=first.params, method="newton", maxiter=100, disp=0)
        if fit_.mle_retvals["converged"] and np.isfinite(fit_.bse).all() and fit_.params[-1] > 1e-6:
            nb = fit_
    except Exception:  # 沒有過度離散時負二項常無法收斂
        nb = None
    lr_p = float(.5 * st.chi2.sf(max(2 * (nb.llf - pois.llf), 0), 1)) if nb is not None else None
    want = p["model"]
    if want == "negbin" and nb is None:
        raise AnalysisError("負二項模型沒有收斂（資料可能沒有過度離散），請改選 Poisson 或自動判斷。")
    used = "negbin" if want == "negbin" or (want == "auto" and nb is not None and lr_p < .05) else "poisson"
    robust = False
    if used == "negbin":
        b, se = np.asarray(nb.params)[:-1], np.asarray(nb.bse)[:-1]
        alpha = float(nb.params[-1])
        null = sm.NegativeBinomial(y, np.ones((len(y), 1)), offset=offset).fit(method="bfgs", maxiter=500, disp=0)
        chi = max(2 * (nb.llf - null.llf), 0)
    else:
        robust = want == "auto" and dispersion > 1.5
        final = sm.GLM(y, A, family=sm.families.Poisson(), offset=offset).fit(cov_type="HC0") if robust else pois
        b, se, alpha = np.asarray(final.params), np.asarray(final.bse), None
        null = sm.GLM(y, np.ones((len(y), 1)), family=sm.families.Poisson(), offset=offset).fit()
        chi = max(float(null.deviance - pois.deviance), 0)
    sd = np.r_[0, X.std().to_numpy()]
    if not np.isfinite(se).all() or (np.abs(b) * sd > 15).any() or (se * sd > 50).any():
        raise failed
    k = len(X.columns)
    model_p = float(st.chi2.sf(chi, k))
    name = "負二項迴歸" if used == "negbin" else "Poisson 迴歸" + ("（穩健標準誤）" if robust else "")
    why = {"negbin": "使用者指定", "poisson": "使用者指定"}[want] if want != "auto" else (
        "過度離散檢定顯著，自動改用負二項" if used == "negbin"
        else "離散偏高但負二項不適用或未顯著，用 Poisson 加穩健標準誤" if robust else "沒有明顯過度離散，自動採用 Poisson")
    co, rows = {}, []
    for i, term in enumerate(["常數", *X.columns]):
        z = b[i] / se[i]
        q = float(2 * st.norm.sf(abs(z)))
        irr, lo, hi = (float(np.exp(v)) for v in (b[i], b[i] - 1.959964 * se[i], b[i] + 1.959964 * se[i]))
        co[term] = {"b": float(b[i]), "se": float(se[i]), "irr": irr, "ci_low": lo, "ci_high": hi, "p": q}
        rows.append({"v": term, "b": f2(b[i], 3), "se": f2(se[i], 3), "z": f2(z), "p": fp(q),
                     "irr": "—" if i == 0 else f2(irr), "ci": "—" if i == 0 else f"[{f2(lo)}, {f2(hi)}]"})
    bad = used == "poisson" and dispersion > 1.5
    checks = [check("過度離散", "warn" if bad else "pass",
                    f"Poisson 的 Pearson χ²/df = {f2(dispersion)}" + ("" if lr_p is None else f"；負二項對 Poisson 的概似比檢定 {pt(lr_p)}"),
                    "次數的變動比 Poisson 假設的大，建議改用負二項。" if bad else "")]
    if len(X.columns) > 1:
        checks.append(vif_check(vif_values(X)))
    if (y == 0).mean() > .5:
        checks.append(check("零的比例", "warn", f"{f2((y == 0).mean() * 100, 0)}% 的次數是 0", "若遠多於模型預期，可能需要零膨脹模型。"))
    mu = np.exp(A @ b + (0 if offset is None else offset))
    figure = {"type": "scatter", "title": "實際次數與模型預測", "xLabel": "預測次數", "yLabel": "實際次數",
              "data": [{"x": u, "y": v} for u, v in zip(mu, y)],
              "line": [{"x": 0, "y": 0}, {"x": float(min(mu.max(), y.max())), "y": float(min(mu.max(), y.max()))}]}
    sig = [f"{t}（IRR = {f2(v['irr'])}，95% CI [{f2(v['ci_low'])}, {f2(v['ci_high'])}]，{pt(v['p'])}）"
           for t, v in co.items() if t != "常數" and v["p"] < .05]
    text = (f"以{name}分析{dv}（{why}；*N* = {len(y)}）" + (f"，並以 ln({exposure}) 作為 offset" if exposure else "")
            + f"。整體模型{'達' if model_p < .05 else '未達'}顯著，χ²({k}) = {f2(chi)}，{pt(model_p)}。"
            + (f"顯著的預測變項：{'；'.join(sig)}。" if sig else "沒有達顯著的預測變項。"))
    tables = [table(f"{name}係數", [("v", "變項"), ("b", "B", 1), ("se", "SE", 1), ("z", "z", 1), ("p", "p", 1), ("irr", "IRR"), ("ci", "95% CI")],
                    rows, f"{note} 採用：{name}（{why}）。" + (f"離散參數 α = {f2(alpha, 3)}。" if alpha is not None else "")
                    + (f"已用 ln({exposure}) 校正觀察量。" if exposure else ""))]
    return result(tables, [figure], checks, text,
                  {"model": used, "robust": robust, "dispersion": dispersion, "overdispersion_p": lr_p, "alpha": alpha,
                   "coefficients": co, "chi2": chi, "df": k, "p": model_p, "n": len(y)})


# ── 配對類別 ──────────────────────────────────────────────────────────
@register("paired_proportion", "McNemar／Cochran Q 檢定", GROUP, "同一批對象的「是／否」結果做比較：兩次用 McNemar，三次以上用 Cochran Q",
          [par("columns", "各次（或各方法）的結果欄", "columns", help="每欄都是同樣的兩種值，例如 通過／不通過。"),
           par("event", "要算比例的是哪個值", "text", False, help="例如「通過」；留空時自動挑一個。")])
def paired_proportion(df, p):
    cols = p["columns"]
    if len(cols) < 2:
        raise AnalysisError("請至少選 2 欄。")
    d, note = complete(df, cols, 5, varying=[])
    labels = d[cols].apply(lambda s: s.map(label_of))
    values = sorted(set(labels.to_numpy().ravel()))
    if len(values) != 2:
        raise AnalysisError(f"這些欄位合起來要剛好兩種值，目前 {len(values)} 種（{'、'.join(values[:8])}）；可先用「重新編碼」整理。")
    event = str(p["event"]).strip() if p["event"] else next((v for v in values if v.lower() in ("1", "是", "有", "通過", "陽性", "yes")), values[1])
    if event not in values:
        raise AnalysisError(f"「要算比例的值」只能填：{'、'.join(values)}。")
    X = (labels == event).to_numpy(int)
    n, k = X.shape
    props = X.mean(axis=0)
    desc = table("各欄比例", [("c", "欄位"), ("n", "n", 1), ("k", f"「{event}」人數"), ("p", "比例")],
                 [{"c": c, "n": str(n), "k": str(int(X[:, i].sum())), "p": nz(props[i], 3)} for i, c in enumerate(cols)], note)
    figure = {"type": "bar", "title": f"各欄「{event}」的比例", "x": "name", "series": ["proportion"],
              "data": [{"name": c, "proportion": v} for c, v in zip(cols, props)]}
    checks = []
    if k == 2:
        a, b = X[:, 0], X[:, 1]
        tab = [[int((a & b).sum()), int((a & (1 - b)).sum())], [int(((1 - a) & b).sum()), int(((1 - a) & (1 - b)).sum())]]
        yn, ny = tab[0][1], tab[1][0]
        exact = yn + ny < 25
        stat, pv = None, 1.0
        if yn + ny:
            r = mcnemar(tab, exact=exact, correction=True)
            stat, pv = None if exact else float(r.statistic), float(r.pvalue)
        diff = float(props[1] - props[0])
        se = float(np.sqrt(max(yn + ny - (yn - ny) ** 2 / n, 0)) / n)
        method = "McNemar 精確檢定" if exact else "McNemar 檢定（連續性校正）"
        checks.append(check("不一致配對數", "pass" if yn + ny >= 10 else "warn", f"前後不同的有 {yn + ny} 對",
                            "" if yn + ny >= 10 else "改變的人很少，檢定力不足。"))
        cross = table("配對交叉表", [("r", f"{cols[0]} ＼ {cols[1]}"), ("y", event), ("n", next(v for v in values if v != event))],
                      [{"r": event, "y": str(tab[0][0]), "n": str(yn)},
                       {"r": next(v for v in values if v != event), "y": str(ny), "n": str(tab[1][1])}])
        test = table(method, [("s", "χ²"), ("p", "p", 1), ("d", "比例差（後−前）"), ("ci", "95% CI")],
                     [{"s": f2(stat), "p": fp(pv), "d": nz(diff, 3), "ci": f"[{nz(diff - 1.96 * se, 3)}, {nz(diff + 1.96 * se, 3)}]"}],
                     "不一致配對少於 25 時採二項精確檢定（無 χ² 值）。CI 為 Wald 近似。")
        text = (f"{method}顯示，{cols[0]}與{cols[1]}中「{event}」的比例（{nz(props[0], 3)} 與 {nz(props[1], 3)}）差異"
                f"{'達' if pv < .05 else '未達'}顯著" + (f"，χ²(1) = {f2(stat)}" if stat is not None else "")
                + f"，{pt(pv)}（不一致配對 {yn} 與 {ny}）。")
        stats_ = {"method": "mcnemar", "exact": exact, "chi2": stat, "p": pv, "diff": diff, "b": yn, "c": ny,
                  "proportions": dict(zip(cols, props)), "event": event, "n": n}
        return result([desc, cross, test], [figure], checks, text, stats_)
    if not (np.ptp(X, axis=1) > 0).any():
        raise AnalysisError("每個人各欄的結果都一樣，Cochran Q 無法計算。")
    r = cochrans_q(X, return_object=True)
    stat, pv, dof = float(r.statistic), float(r.pvalue), k - 1
    posthoc = []
    for i, j in combinations(range(k), 2):
        x10, x01 = int((X[:, i] & (1 - X[:, j])).sum()), int(((1 - X[:, i]) & X[:, j]).sum())
        q = float(st.binomtest(x10, x10 + x01).pvalue) if x10 + x01 else 1.0
        posthoc.append({"a": cols[i], "b": cols[j], "diff": float(props[i] - props[j]), "p": q})
    for x, q in zip(posthoc, _adjust([x["p"] for x in posthoc])):
        x["p"] = q
    text = (f"Cochran's Q 檢定顯示，{k} 欄中「{event}」比例的差異{'達' if pv < .05 else '未達'}顯著，"
            f"*Q*({dof}) = {f2(stat)}，{pt(pv)}，*N* = {n}。")
    sig = [f"{x['a']}{'高於' if x['diff'] > 0 else '低於'}{x['b']}" for x in posthoc if x["p"] < .05]
    if pv < .05:
        text += f"Holm 校正之兩兩 McNemar 精確檢定：{'；'.join(sig) if sig else '未發現顯著的兩兩差異'}。"
    tables = [desc, table("Cochran Q 檢定", [("q", "Q", 1), ("df", "df", 1), ("p", "p", 1)], [{"q": f2(stat), "df": str(dof), "p": fp(pv)}]),
              table("事後比較（McNemar 精確，Holm 校正）", [("pair", "比較"), ("d", "比例差"), ("p", "校正後 p")],
                    [{"pair": f"{x['a']} − {x['b']}", "d": nz(x["diff"], 3), "p": fp(x["p"])} for x in posthoc])]
    return result(tables, [figure], checks, text,
                  {"method": "cochran", "q": stat, "df": dof, "p": pv, "posthoc": posthoc,
                   "proportions": dict(zip(cols, props)), "event": event, "n": n})


# ── 隨機分組 ──────────────────────────────────────────────────────────
def _whole(v, label, lo, hi) -> int:
    if v != int(v) or not lo <= v <= hi:
        raise AnalysisError(f"「{label}」必須是 {lo} 到 {hi} 之間的整數。")
    return int(v)


@register("randomize", "隨機分組", GROUP, "研究開始前產生分派名單；同樣的設定與種子會得到同一份名單",
          [par("n", "總人數", "number", help="最多 1000。"),
           par("groups", "組名", "text", True, "實驗組,對照組", help="用逗號分開。"),
           par("block", "區塊大小", "number", False, help="要是組數的倍數，例如兩組用 4 或 6；留空代表整批一起打散。"),
           par("seed", "亂數種子", "number", False, 2024, help="任意整數；寫進研究計畫，別人就能重現。")],
          needs_dataset=False)
def randomize(df, p):
    n = _whole(p["n"], "總人數", 2, 1000)
    names = [x.strip() for x in re.split(SEP, p["groups"]) if x.strip()]
    g = len(names)
    if not 2 <= g <= 10 or len(set(names)) != g:
        raise AnalysisError("組名請填 2 到 10 個不重複的名稱，用逗號分開。")
    if n < g:
        raise AnalysisError("總人數不可以少於組數。")
    seed = _whole(p["seed"], "亂數種子", 0, 2 ** 31 - 1)
    block = None
    if p["block"] is not None:
        block = _whole(p["block"], "區塊大小", g, 1000)
        if block % g:
            raise AnalysisError(f"區塊大小必須是組數（{g}）的倍數。")
    rng = np.random.default_rng(seed)
    assigned: list[str] = []
    if block:
        while len(assigned) < n:
            assigned += [names[i] for i in rng.permutation(np.repeat(np.arange(g), block // g))]
        assigned = assigned[:n]
    else:
        order = rng.permutation(g)  # 除不盡時，多出的名額給哪一組也隨機
        assigned = [names[i] for i in rng.permutation(np.resize(order, n))]
    counts = {name: assigned.count(name) for name in names}
    rows = [{"i": str(i + 1), "g": a, **({"b": str(i // block + 1)} if block else {})} for i, a in enumerate(assigned)]
    how = f"區塊隨機（區塊大小 {block}）" if block else "整批隨機排列（各組人數最多差 1）"
    repro = f"{how}；NumPy {np.__version__} default_rng（PCG64），種子 = {seed}，總人數 {n}，組別依序為 {'、'.join(names)}。"
    checks = []
    if block and n % block:
        checks.append(check("最後一個區塊", "warn", "總人數不是區塊大小的倍數", "最後一個區塊不完整，各組人數可能略有差距。"))
    checks.append(check("分派隱匿", "warn", "這份名單會顯示全部分派結果", "收案的人不應事先看到下一位的組別，建議由第三人保管名單。"))
    tables = [table("各組人數", [("g", "組別"), ("n", "n", 1)], [{"g": k, "n": str(v)} for k, v in counts.items()]),
              table("分派名單", [("i", "序號")] + ([("b", "區塊")] if block else []) + [("g", "組別")], rows, repro)]
    text = (f"以電腦產生之亂數將 {n} 名參與者分派至 {'、'.join(f'{k}（*n* = {v}）' for k, v in counts.items())}。"
            f"方法：{repro}")
    return result(tables, [], checks, text, {"counts": counts, "assignment": assigned, "seed": seed, "block": block, "n": n})
