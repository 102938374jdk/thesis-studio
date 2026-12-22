"""G*Power 式檢定力分析（以非中心 t／F 分配直接計算）。"""
from __future__ import annotations

import math

import numpy as np
from scipy import stats as st
from scipy.optimize import brentq

from .base import AnalysisError, check, f2, nz, par, register, result, table

TESTS = {"ttest_ind": ("獨立樣本 t 檢定", "d"), "ttest_paired": ("配對樣本 t 檢定", "dz"),
         "anova": ("單因子 ANOVA", "f"), "correlation": ("Pearson 相關", "r"), "regression": ("多元迴歸（整體 R²）", "f²")}
MODES = {"apriori": "事前（求樣本數）", "posthoc": "事後（求檢定力）", "sensitivity": "敏感度（求最小效果量）"}
MAX_N = 1_000_000


def power_at(test: str, es: float, n: float, alpha: float, tails: int, groups: int, predictors: int) -> float:
    """n：獨立 t 為每組人數，其餘為總人數（配對為對數）。"""
    if test in ("ttest_ind", "ttest_paired"):
        dof = 2 * n - 2 if test == "ttest_ind" else n - 1
        ncp = es * math.sqrt(n / 2 if test == "ttest_ind" else n)
        crit = st.t.isf(alpha / tails, dof)
        out = st.nct.sf(crit, dof, ncp) + (st.nct.cdf(-crit, dof, ncp) if tails == 2 else 0)
    elif test == "correlation":
        # Fisher z 近似（與 G*Power 精確雙變量常態法相差約 1 人）
        mu = math.atanh(es) * math.sqrt(n - 3)
        crit = st.norm.isf(alpha / tails)
        out = st.norm.sf(crit - mu) + (st.norm.cdf(-crit - mu) if tails == 2 else 0)
    else:
        df1 = groups - 1 if test == "anova" else predictors
        df2 = n - groups if test == "anova" else n - predictors - 1
        lam = (es ** 2 if test == "anova" else es) * n
        out = st.ncf.sf(st.f.isf(alpha, df1, df2), df1, df2, lam)
    out = float(out)
    if not math.isfinite(out):
        # nct/ncf 在極大非中心參數時會溢位，此時檢定力趨近 1
        out = 1.0
    return min(max(out, 0.0), 1.0)


def _min_n(test, groups, predictors) -> int:
    return {"ttest_ind": 2, "ttest_paired": 2, "correlation": 4, "anova": groups + 1, "regression": predictors + 2}[test]


def solve_n(test, es, alpha, power, tails, groups, predictors) -> int:
    f = lambda n: power_at(test, es, n, alpha, tails, groups, predictors)
    lo = _min_n(test, groups, predictors)
    hi = lo
    while f(hi) < power:
        hi *= 2
        if hi > MAX_N:
            raise AnalysisError("所需樣本超過一百萬，請確認效果量是否過小。")
    lo = max(lo, hi // 2)
    while lo < hi:
        mid = (lo + hi) // 2
        if f(mid) >= power:
            hi = mid
        else:
            lo = mid + 1
    return math.ceil(lo / groups) * groups if test == "anova" else lo


@register("power", "樣本數與檢定力估算", "設計", "G*Power 式事前、事後與敏感度分析",
          [par("test", "檢定類型", "select", True, "ttest_ind", [(k, v[0]) for k, v in TESTS.items()]),
           par("mode", "分析模式", "select", False, "apriori", list(MODES.items())),
           par("effect", "效果量", "number", False, help="d／dz／f／r／f²（事前與事後分析必填）。"),
           par("alpha", "α", "number", False, 0.05), par("power", "目標檢定力", "number", False, 0.80),
           par("n", "樣本數", "number", False, help="事後與敏感度分析必填；獨立 t 為每組人數，其餘為總人數。"),
           par("groups", "組數（ANOVA）", "number", False, 3), par("predictors", "預測變項數（迴歸）", "number", False, 3),
           par("tails", "尾數（t 與相關）", "select", False, "2", [("2", "雙尾"), ("1", "單尾")])],
          needs_dataset=False)
def power_analysis(df, p):
    test, mode, alpha, target = p["test"], p["mode"], p["alpha"], p["power"]
    tails, groups, preds = int(p["tails"]), int(p["groups"]), int(p["predictors"])
    es, n = p["effect"], p["n"]
    if not 0 < alpha < .5:
        raise AnalysisError("α 需介於 0 與 .5 之間。")
    if mode != "posthoc" and not alpha < target < 1:
        raise AnalysisError("目標檢定力需大於 α 且小於 1。")
    if test == "anova" and not 2 <= groups <= 100:
        raise AnalysisError("組數需介於 2 與 100。")
    if test == "regression" and not 1 <= preds <= 100:
        raise AnalysisError("預測變項數需介於 1 與 100。")
    if mode != "sensitivity":
        if es is None:
            raise AnalysisError("請填寫效果量。")
        es = abs(es)
        if es <= 0 or (test == "correlation" and es >= 1) or es > 100:
            raise AnalysisError("效果量必須大於 0（相關係數需小於 1，且不超過 100）。")
    if mode != "apriori":
        if n is None or n < _min_n(test, groups, preds) or n > MAX_N:
            raise AnalysisError(f"請填寫樣本數（至少 {_min_n(test, groups, preds)}，至多一百萬）。")
        n = int(n)
    if mode == "apriori":
        n = solve_n(test, es, alpha, target, tails, groups, preds)
    elif mode == "sensitivity":
        upper = .999999 if test == "correlation" else 100.0
        g = lambda e: power_at(test, e, n, alpha, tails, groups, preds) - target
        if g(upper) < 0:
            raise AnalysisError("此樣本數下無法達到目標檢定力，請增加樣本。")
        es = float(brentq(g, 1e-6, upper))
    achieved = power_at(test, es, n, alpha, tails, groups, preds)
    total = 2 * n if test == "ttest_ind" else n
    label, sym = TESTS[test]
    n_text = f"每組 {n} 人（總計 {total} 人）" if test == "ttest_ind" else f"{n} 對" if test == "ttest_paired" else f"總計 {n} 人"
    extra = f"、{groups} 組" if test == "anova" else f"、{preds} 個預測變項" if test == "regression" else \
        "、雙尾" if tails == 2 else "、單尾"
    if mode == "apriori":
        text = (f"事前檢定力分析（{label}{extra}，*{sym}* = {f2(es)}，α = {nz(alpha, 3)}，目標檢定力 {nz(target)}）"
                f"顯示至少需要{n_text}，實際檢定力為 {nz(achieved, 3)}。")
    elif mode == "posthoc":
        text = f"在{n_text}、*{sym}* = {f2(es)}、α = {nz(alpha, 3)}（{label}{extra}）下，檢定力為 {nz(achieved, 3)}。"
    else:
        text = (f"敏感度分析（{label}{extra}）：在{n_text}、α = {nz(alpha, 3)}、檢定力 {nz(target)} 下，"
                f"可偵測的最小效果量為 *{sym}* = {f2(es, 3)}。")
    top = max(int(n * 2), _min_n(test, groups, preds) + 20)
    grid = sorted({int(v) for v in np.linspace(_min_n(test, groups, preds) + 1, top, 25)} | {n})
    checks = [] if mode == "apriori" else [check("檢定力", "pass" if achieved >= .8 else "warn", f"1 − β = {nz(achieved, 3)}",
                                                 "" if achieved >= .8 else "檢定力低於 .80，未顯著結果不代表沒有效果。")]
    if mode == "posthoc":
        checks.append(check("解讀提醒", "warn", "事後檢定力若以觀察到的效果量計算，僅為 p 值的轉換", "建議改以事前或敏感度分析報告。"))
    return result(
        [table("檢定力分析", [("t", "檢定"), ("es", sym, 1), ("a", "α"), ("n", "每組 n" if test == "ttest_ind" else "n", 1), ("total", "總人數"), ("pw", "檢定力")],
               [{"t": label, "es": f2(es, 3), "a": nz(alpha, 3), "n": str(n), "total": str(total), "pw": nz(achieved, 3)}],
               "相關以 Fisher *z* 近似；其餘以非中心分配計算（迴歸與 ANOVA 之 λ = 效果量 × 總 *N*）。")],
        [{"type": "line", "title": "檢定力曲線", "x": "n", "series": ["power"],
          "data": [{"n": v, "power": power_at(test, es, v, alpha, tails, groups, preds)} for v in grid]}],
        checks, text, {"test": test, "mode": mode, "effect": es, "alpha": alpha, "n": n, "total_n": total, "power": achieved})
