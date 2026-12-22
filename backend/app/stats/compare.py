"""組間與配對比較（母數與無母數）。"""
from __future__ import annotations

from itertools import combinations

import numpy as np
import statsmodels.api as sm
from scipy import stats as st
from statsmodels.stats.multicomp import pairwise_tukeyhsd
from statsmodels.stats.oneway import anova_oneway

from .base import AnalysisError, alt, check, complete, f2, fdf, fp, nz, par, pt, register, result, table
from .descriptive import histogram, normality

PAIR_PARAMS = [par("pre", "前測／第一次測量", "column", numeric_only=True),
               par("post", "後測／第二次測量", "column", numeric_only=True)]


def _pairs(df, p):
    pre, post = p["pre"], p["post"]
    if pre == post:
        raise AnalysisError("前測與後測不可選同一欄。")
    d, note = complete(df, [pre, post], 3, varying=[])
    x, y = d[pre].to_numpy(float), d[post].to_numpy(float)
    if np.ptp(y - x) == 0:
        raise AnalysisError("所有差異分數完全相同，無法進行配對檢定。")
    return pre, post, x, y, note


def _pair_table(pre, post, x, y, note):
    rows = [{"v": n, "n": str(len(a)), "m": f2(a.mean()), "sd": f2(a.std(ddof=1)), "mdn": f2(np.median(a))}
            for n, a in ((pre, x), (post, y), ("差異（後－前）", y - x))]
    return table("配對描述統計", [("v", "測量"), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("mdn", "Mdn", 1)], rows, note)


def _pair_bar(pre, post, x, y):
    return {"type": "bar", "title": "前後測平均數", "x": "name", "series": ["mean"],
            "data": [{"name": pre, "mean": x.mean()}, {"name": post, "mean": y.mean()}]}


@register("paired_t", "配對樣本 t 檢定", "比較", "前後測差異分數、效果量 dz 與信賴區間", PAIR_PARAMS)
def paired_t(df, p):
    pre, post, x, y, note = _pairs(df, p)
    diff = y - x
    n = len(diff)
    t, pv = st.ttest_rel(y, x)
    sd = diff.std(ddof=1)
    half = st.t.ppf(.975, n - 1) * sd / np.sqrt(n)
    lo, hi = diff.mean() - half, diff.mean() + half
    dz = diff.mean() / sd
    status, w, wp, detail = normality(diff)
    checks = [check("差異分數常態性", status, detail,
                    "" if status == "pass" else "差異分數偏離常態，建議以 Wilcoxon 符號等級檢定對照。",
                    None if status == "pass" else alt("wilcoxon", "改用 Wilcoxon", {"pre": pre, "post": post}))]
    direction = "高於" if diff.mean() > 0 else "低於"
    verdict = f"{post}顯著{direction}{pre}" if pv < .05 else f"{pre}與{post}之差異未達顯著"
    text = (f"配對樣本 *t* 檢定顯示，{verdict}，*t*({n - 1}) = {f2(t)}，{pt(pv)}，平均差異 {f2(diff.mean())}，"
            f"95% CI [{f2(lo)}, {f2(hi)}]，Cohen's *dz* = {f2(dz)}。")
    return result(
        [_pair_table(pre, post, x, y, note),
         table("配對樣本 t 檢定", [("md", "平均差"), ("t", "t", 1), ("df", "df", 1), ("p", "p", 1), ("ci", "95% CI"), ("dz", "dz", 1)],
               [{"md": f2(diff.mean()), "t": f2(t), "df": str(n - 1), "p": fp(pv), "ci": f"[{f2(lo)}, {f2(hi)}]", "dz": f2(dz)}],
               "差異 = 後測 − 前測。")],
        [_pair_bar(pre, post, x, y), histogram(__import__("pandas").Series(diff), "差異分數分配")],
        checks, text,
        {"t": t, "df": n - 1, "p": pv, "mean_diff": diff.mean(), "sd_diff": sd, "ci_low": lo, "ci_high": hi, "dz": dz, "n": n})


@register("wilcoxon", "Wilcoxon 符號等級檢定", "比較", "配對資料的無母數檢定", PAIR_PARAMS)
def wilcoxon(df, p):
    pre, post, x, y, note = _pairs(df, p)
    diff = y - x
    nzd = diff[diff != 0]
    n = len(nzd)
    if n < 3:
        raise AnalysisError("非零差異少於 3 筆，無法進行 Wilcoxon 檢定。")
    res = st.wilcoxon(y, x)
    ranks = st.rankdata(np.abs(nzd))
    wpos, wneg = ranks[nzd > 0].sum(), ranks[nzd < 0].sum()
    _, ties = np.unique(np.abs(nzd), return_counts=True)
    var = n * (n + 1) * (2 * n + 1) / 24 - (ties ** 3 - ties).sum() / 48
    z = (wpos - n * (n + 1) / 4) / np.sqrt(var)
    r = z / np.sqrt(n)
    pv = float(res.pvalue)
    rbc = (wpos - wneg) / (wpos + wneg)
    verdict = f"{post}顯著{'高於' if z > 0 else '低於'}{pre}" if pv < .05 else f"{pre}與{post}之差異未達顯著"
    text = (f"Wilcoxon 符號等級檢定顯示，{verdict}（前測 *Mdn* = {f2(np.median(x))}，後測 *Mdn* = {f2(np.median(y))}），"
            f"*W* = {f2(res.statistic)}，*z* = {f2(z)}，{pt(pv)}，*r* = {nz(r)}。")
    return result(
        [_pair_table(pre, post, x, y, note),
         table("Wilcoxon 檢定", [("w", "W", 1), ("z", "z", 1), ("p", "p", 1), ("r", "r", 1), ("rb", "等級雙列相關")],
               [{"w": f2(res.statistic), "z": f2(z), "p": fp(pv), "r": nz(r), "rb": nz(rbc)}],
               f"排除差異為 0 者 {len(diff) - n} 筆後 *n* = {n}。")],
        [_pair_bar(pre, post, x, y)], [], text,
        {"W": res.statistic, "z": z, "p": pv, "r": r, "rank_biserial": rbc, "n": n})


GROUP_PARAMS = [par("dv", "依變項", "column", numeric_only=True), par("group", "分組變項", "column")]
TWO_PARAMS = GROUP_PARAMS + [
    par("group_a", "組別 A", "text", False, help="分組超過兩類時必填。"), par("group_b", "組別 B", "text", False)]


def _groups(df, p, min_per=2, two=False):
    dv, group = p["dv"], p["group"]
    if dv == group:
        raise AnalysisError("依變項與分組變項不可相同。")
    d, note = complete(df, [dv, group], 4, varying=[dv])
    keys = sorted(d[group].unique(), key=lambda v: (str(type(v)), v))
    names = {(f"{k:g}" if isinstance(k, float) else str(k)): k for k in keys}
    if two:
        a, b = p.get("group_a"), p.get("group_b")
        if a or b:
            if a not in names or b not in names or a == b:
                raise AnalysisError(f"請指定兩個不同且存在的組別（可選：{'、'.join(list(names)[:10])}）。")
            names = {a: names[a], b: names[b]}
        elif len(names) != 2:
            raise AnalysisError(f"分組變項「{group}」有 {len(names)} 組；請指定組別 A 與 B，或改用 ANOVA／Kruskal–Wallis。")
        d = d[d[group].isin(list(names.values()))]
        note = f"有效 *N* = {len(d)}（依 {dv}、{group} 做 listwise 排除）。"
    if not 2 <= len(names) <= 30:
        raise AnalysisError(f"分組變項「{group}」需有 2 至 30 組，目前 {len(names)} 組。")
    parts = [(n, d[d[group] == k][dv].to_numpy(float)) for n, k in names.items()]
    small = [n for n, x in parts if len(x) < min_per]
    if small:
        raise AnalysisError(f"組別「{'、'.join(small)}」人數少於 {min_per}，請合併或排除該組。")
    return dv, group, parts, note


def _group_table(dv, group, parts, note):
    rows = [{"g": g, "n": str(len(x)), "m": f2(x.mean()), "sd": f2(x.std(ddof=1)), "mdn": f2(np.median(x))} for g, x in parts]
    return table(f"{dv}之分組描述統計", [("g", group), ("n", "n", 1), ("m", "M", 1), ("sd", "SD", 1), ("mdn", "Mdn", 1)], rows, note)


def _group_bar(dv, parts):
    return {"type": "bar", "title": f"各組{dv}平均數", "x": "name", "series": ["mean"],
            "data": [{"name": g, "mean": x.mean()} for g, x in parts]}


def _normality_check(parts, alternative):
    res = [(g, normality(x)) for g, x in parts]
    worst = max((r[1][0] for r in res), key=["pass", "warn", "fail"].index)
    return check("各組常態性", worst, "；".join(f"{g}：{s[3]}" for g, s in res),
                 "" if worst == "pass" else "偏離常態，建議以無母數檢定對照。", None if worst == "pass" else alternative)


def _levene(parts):
    w, p = st.levene(*[x for _, x in parts], center="median")
    return float(w), float(p)


@register("independent_t", "獨立樣本 t 檢定", "比較", "兩組比較；Levene 檢定並於變異不等時採 Welch", TWO_PARAMS)
def independent_t(df, p):
    dv, group, parts, note = _groups(df, p, two=True)
    (ga, a), (gb, b) = parts
    if a.var() == 0 and b.var() == 0:
        raise AnalysisError("兩組內部都沒有變異，無法進行 t 檢定。")
    lw, lp = _levene(parts)
    welch = bool(np.isfinite(lp) and lp < .05)
    res = st.ttest_ind(a, b, equal_var=not welch)
    va, vb, na, nb = a.var(ddof=1), b.var(ddof=1), len(a), len(b)
    sp = np.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    if welch:
        se = np.sqrt(va / na + vb / nb)
        dof = se ** 4 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    else:
        dof, se = na + nb - 2, sp * np.sqrt(1 / na + 1 / nb)
    md = a.mean() - b.mean()
    half = st.t.ppf(.975, dof) * se
    d_ = md / sp
    checks = [check("變異數同質性", "pass" if not welch else "warn", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                    "已自動改用 Welch 校正。" if welch else ""),
              _normality_check(parts, alt("mannwhitney", "改用 Mann–Whitney U",
                                          {"dv": dv, "group": group, "group_a": ga, "group_b": gb}))]
    name = "Welch *t* 檢定" if welch else "獨立樣本 *t* 檢定"
    verdict = (f"{ga}組的{dv}顯著{'高於' if md > 0 else '低於'}{gb}組" if res.pvalue < .05
               else f"{ga}組與{gb}組的{dv}差異未達顯著")
    text = (f"{name}顯示，{verdict}，*t*({fdf(dof)}) = {f2(res.statistic)}，{pt(res.pvalue)}，平均差 {f2(md)}，"
            f"95% CI [{f2(md - half)}, {f2(md + half)}]，Cohen's *d* = {f2(d_)}。")
    return result(
        [_group_table(dv, group, parts, note),
         table("Welch t 檢定" if welch else "獨立樣本 t 檢定",
               [("md", "平均差"), ("t", "t", 1), ("df", "df", 1), ("p", "p", 1), ("ci", "95% CI"), ("d", "d", 1)],
               [{"md": f2(md), "t": f2(res.statistic), "df": fdf(dof), "p": fp(res.pvalue),
                 "ci": f"[{f2(md - half)}, {f2(md + half)}]", "d": f2(d_)}], f"平均差 = {ga} − {gb}。")],
        [_group_bar(dv, parts)], checks, text,
        {"t": res.statistic, "df": dof, "p": res.pvalue, "mean_diff": md, "d": d_, "welch": welch,
         "levene_F": lw, "levene_p": lp, "ci_low": md - half, "ci_high": md + half, "n": na + nb})


@register("mannwhitney", "Mann–Whitney U 檢定", "比較", "兩組的無母數比較", TWO_PARAMS)
def mannwhitney(df, p):
    dv, group, parts, note = _groups(df, p, two=True)
    (ga, a), (gb, b) = parts
    res = st.mannwhitneyu(a, b, alternative="two-sided")
    na, nb = len(a), len(b)
    n = na + nb
    _, ties = np.unique(np.concatenate([a, b]), return_counts=True)
    var = na * nb / 12 * (n + 1 - (ties ** 3 - ties).sum() / (n * (n - 1)))
    if var <= 0:
        raise AnalysisError("依變項沒有變異，無法進行檢定。")
    z = (res.statistic - na * nb / 2) / np.sqrt(var)
    r = z / np.sqrt(n)
    verdict = (f"{ga}組的{dv}等級顯著{'高於' if z > 0 else '低於'}{gb}組" if res.pvalue < .05
               else f"{ga}組與{gb}組的{dv}差異未達顯著")
    text = (f"Mann–Whitney *U* 檢定顯示，{verdict}（*Mdn* = {f2(np.median(a))} 與 {f2(np.median(b))}），"
            f"*U* = {f2(res.statistic)}，*z* = {f2(z)}，{pt(res.pvalue)}，*r* = {nz(r)}。")
    return result(
        [_group_table(dv, group, parts, note),
         table("Mann–Whitney U 檢定", [("u", "U", 1), ("z", "z", 1), ("p", "p", 1), ("r", "r", 1)],
               [{"u": f2(res.statistic), "z": f2(z), "p": fp(res.pvalue), "r": nz(r)}], f"*U* 為{ga}組之統計量。")],
        [_group_bar(dv, parts)], [], text, {"U": res.statistic, "z": z, "p": res.pvalue, "r": r, "n": n})


@register("anova", "單因子變異數分析", "比較", "含同質性檢定、Welch 校正與事後比較", GROUP_PARAMS)
def anova(df, p):
    dv, group, parts, note = _groups(df, p)
    xs = [x for _, x in parts]
    allx = np.concatenate(xs)
    k, n = len(xs), len(allx)
    ssb = sum(len(x) * (x.mean() - allx.mean()) ** 2 for x in xs)
    ssw = sum(((x - x.mean()) ** 2).sum() for x in xs)
    if ssw <= 0:
        raise AnalysisError("各組內部沒有變異，無法進行 ANOVA。")
    dfb, dfw = k - 1, n - k
    F, pv = st.f_oneway(*xs)
    msw = ssw / dfw
    eta = ssb / (ssb + ssw)
    om = max(0.0, (ssb - dfb * msw) / (ssb + ssw + msw))
    lw, lp = _levene(parts)
    hetero = bool(np.isfinite(lp) and lp < .05) and all(x.var() > 0 for x in xs)
    checks = [check("變異數同質性", "warn" if hetero else "pass", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                    "已改以 Welch ANOVA 與 Games–Howell 事後比較為準。" if hetero else ""),
              _normality_check(parts, alt("kruskal", "改用 Kruskal–Wallis", {"dv": dv, "group": group}))]
    tables = [_group_table(dv, group, parts, note),
              table("變異數分析摘要表", [("src", "來源"), ("ss", "SS", 1), ("df", "df", 1), ("ms", "MS", 1), ("f", "F", 1), ("p", "p", 1), ("es", "η²")],
                    [{"src": "組間", "ss": f2(ssb), "df": str(dfb), "ms": f2(ssb / dfb), "f": f2(F), "p": fp(pv), "es": nz(eta)},
                     {"src": "組內", "ss": f2(ssw), "df": str(dfw), "ms": f2(msw), "f": "", "p": "", "es": ""},
                     {"src": "總和", "ss": f2(ssb + ssw), "df": str(n - 1), "ms": "", "f": "", "p": "", "es": ""}],
                    f"ω² = {nz(om)}。")]
    stats = {"F": F, "df_between": dfb, "df_within": dfw, "p": pv, "eta2": eta, "omega2": om, "levene_p": lp, "n": n}
    use_F, use_df, use_p = F, f"{dfb}, {dfw}", pv
    if hetero:
        w = anova_oneway(xs, use_var="unequal", welch_correction=True)
        use_F, use_p = float(w.statistic), float(w.pvalue)
        use_df = f"{dfb}, {f2(w.df_denom)}"
        stats.update(welch_F=use_F, welch_df=w.df_denom, welch_p=use_p)
        tables.append(table("Welch ANOVA", [("f", "F", 1), ("df", "df", 1), ("p", "p", 1)],
                            [{"f": f2(use_F), "df": use_df, "p": fp(use_p)}]))
    posthoc = []
    if k > 2:
        if hetero:
            for (ga, a), (gb, b) in combinations(parts, 2):
                va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
                q = abs(a.mean() - b.mean()) / np.sqrt((va + vb) / 2)
                dof = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
                posthoc.append((ga, gb, a.mean() - b.mean(), float(st.studentized_range.sf(q, k, dof))))
        else:
            tk = pairwise_tukeyhsd(allx, np.concatenate([[i] * len(x) for i, x in enumerate(xs)]))
            for (i, j), pa in zip(combinations(range(k), 2), tk.pvalues):
                posthoc.append((parts[i][0], parts[j][0], xs[i].mean() - xs[j].mean(), float(pa)))
        tables.append(table("事後比較（Games–Howell）" if hetero else "事後比較（Tukey HSD）",
                            [("pair", "比較"), ("md", "平均差"), ("p", "p", 1)],
                            [{"pair": f"{a} − {b}", "md": f2(m), "p": fp(q)} for a, b, m, q in posthoc]))
        stats["posthoc"] = [{"a": a, "b": b, "mean_diff": m, "p": q} for a, b, m, q in posthoc]
    sig = [f"{a}{'高於' if m > 0 else '低於'}{b}（{pt(q)}）" for a, b, m, q in posthoc if q < .05]
    text = (f"{'Welch ' if hetero else ''}單因子變異數分析顯示，不同{group}在{dv}上的差異{'達' if use_p < .05 else '未達'}顯著，"
            f"*F*({use_df}) = {f2(use_F)}，{pt(use_p)}，η² = {nz(eta)}。")
    if k > 2 and use_p < .05:
        text += f"事後比較顯示：{'；'.join(sig)}。" if sig else "事後比較未發現任兩組間有顯著差異。"
    return result(tables, [_group_bar(dv, parts)], checks, text, stats)


@register("kruskal", "Kruskal–Wallis 檢定", "比較", "多組的無母數比較，含 Dunn 事後比較", GROUP_PARAMS)
def kruskal(df, p):
    dv, group, parts, note = _groups(df, p)
    xs = [x for _, x in parts]
    allx = np.concatenate(xs)
    n, k = len(allx), len(xs)
    H, pv = st.kruskal(*xs)
    eps = H / (n - 1)
    ranks = st.rankdata(allx)
    idx = np.cumsum([0] + [len(x) for x in xs])
    mr = [ranks[idx[i]:idx[i + 1]].mean() for i in range(k)]
    _, ties = np.unique(allx, return_counts=True)
    base = n * (n + 1) / 12 - (ties ** 3 - ties).sum() / (12 * (n - 1))
    posthoc = []
    if k > 2:
        m = k * (k - 1) / 2
        for i, j in combinations(range(k), 2):
            z = (mr[i] - mr[j]) / np.sqrt(base * (1 / len(xs[i]) + 1 / len(xs[j])))
            posthoc.append((parts[i][0], parts[j][0], z, min(1.0, float(2 * st.norm.sf(abs(z)) * m))))
    tables = [_group_table(dv, group, parts, note),
              table("Kruskal–Wallis 檢定", [("h", "H", 1), ("df", "df", 1), ("p", "p", 1), ("es", "ε²")],
                    [{"h": f2(H), "df": str(k - 1), "p": fp(pv), "es": nz(eps)}])]
    if posthoc:
        tables.append(table("事後比較（Dunn，Bonferroni 校正）", [("pair", "比較"), ("z", "z", 1), ("p", "校正後 p")],
                            [{"pair": f"{a} − {b}", "z": f2(z), "p": fp(q)} for a, b, z, q in posthoc]))
    sig = [f"{a}{'高於' if z > 0 else '低於'}{b}" for a, b, z, q in posthoc if q < .05]
    text = (f"Kruskal–Wallis 檢定顯示，不同{group}在{dv}上的差異{'達' if pv < .05 else '未達'}顯著，"
            f"*H*({k - 1}) = {f2(H)}，{pt(pv)}，ε² = {nz(eps)}。")
    if posthoc and pv < .05:
        text += f"事後比較顯示：{'；'.join(sig)}。" if sig else "校正後事後比較未發現顯著的兩兩差異。"
    return result(tables, [_group_bar(dv, parts)], [], text,
                  {"H": H, "df": k - 1, "p": pv, "epsilon2": eps, "n": n,
                   "posthoc": [{"a": a, "b": b, "z": z, "p": q} for a, b, z, q in posthoc]})


@register("ancova", "共變數分析", "比較", "扣除前測差異後比較各組後測；含迴歸斜率同質性檢定與調整後平均數",
          [par("dv", "依變項（後測）", "column", numeric_only=True), par("group", "分組變項", "column"),
           par("covariate", "共變量（前測）", "column", numeric_only=True)])
def ancova(df, p):
    dv, group, cov = p["dv"], p["group"], p["covariate"]
    if len({dv, group, cov}) < 3:
        raise AnalysisError("後測、分組與前測必須是三個不同的欄位。")
    d, _ = complete(df, [dv, group, cov], 6, varying=[dv, cov])
    dv, group, parts, _ = _groups(d, p, min_per=3)
    note = f"有效 *N* = {len(d)}" + (f"（listwise 排除 {len(df) - len(d)} 筆缺失資料）" if len(d) < len(df) else "") + "。"
    names = [g for g, _ in parts]
    label = d[group].map(lambda v: f"{v:g}" if isinstance(v, float) else str(v)).to_numpy()
    y, x = d[dv].to_numpy(float), d[cov].to_numpy(float)
    xc = x - x.mean()
    G = np.column_stack([(label == g).astype(float) for g in names])
    k, n = len(names), len(d)
    if any(np.ptp(x[label == g]) == 0 for g in names):
        raise AnalysisError(f"有組別的「{cov}」全部相同，無法檢定迴歸斜率是否一致。")
    if n <= 2 * k:
        raise AnalysisError("樣本數不足以進行共變數分析。")
    full = sm.OLS(y, np.column_stack([G, xc])).fit()  # 各組截距＋共同斜率；共變量置中，故截距即調整後平均數
    slopes = sm.OLS(y, np.column_stack([G, G * xc[:, None]])).fit()
    if full.ssr <= 1e-10 * max(((y - y.mean()) ** 2).sum(), 1):
        raise AnalysisError("前測與組別可完全解釋後測（殘差為零），請確認沒有選到同一份分數。")
    dfe, mse = n - k - 1, full.ssr / (n - k - 1)
    ss_g = sm.OLS(y, np.column_stack([np.ones(n), xc])).fit().ssr - full.ssr
    ss_c = sm.OLS(y, G).fit().ssr - full.ssr
    F, Fc = ss_g / (k - 1) / mse, ss_c / mse
    pv, pc = float(st.f.sf(F, k - 1, dfe)), float(st.f.sf(Fc, 1, dfe))
    eta, etac = ss_g / (ss_g + full.ssr), ss_c / (ss_c + full.ssr)
    Fs = (full.ssr - slopes.ssr) / (k - 1) / (slopes.ssr / (n - 2 * k)) if slopes.ssr > 0 else np.inf
    ps = float(st.f.sf(Fs, k - 1, n - 2 * k))
    V, m = np.asarray(full.cov_params()), np.asarray(full.params)
    tcrit = st.t.ppf(.975, dfe)
    adj = [{"group": g, "mean": m[i], "se": np.sqrt(V[i, i])} for i, g in enumerate(names)]
    pairs, m_tests = [], k * (k - 1) / 2
    for i, j in combinations(range(k), 2):
        md, se = m[i] - m[j], np.sqrt(V[i, i] + V[j, j] - 2 * V[i, j])
        pairs.append({"a": names[i], "b": names[j], "mean_diff": md, "se": se, "p": min(1.0, float(2 * st.t.sf(abs(md / se), dfe)) * m_tests)})
    resid = np.asarray(full.resid)
    lw, lp = _levene([(g, resid[label == g]) for g in names])
    norm = normality(resid)
    checks = [check("迴歸斜率同質性", "fail" if ps < .05 else "pass", f"*F*({k - 1}, {n - 2 * k}) = {f2(Fs)}, {pt(ps)}",
                    "各組的前測與後測關係不同，不適合直接解讀共變數分析，建議改報告組別與前測的交互作用。" if ps < .05 else ""),
              check("殘差變異數同質性", "warn" if lp < .05 else "pass", f"Levene *F* = {f2(lw)}, {pt(lp)}",
                    "各組殘差的離散程度不同，結果需保守解讀。" if lp < .05 else ""),
              check("殘差常態性", norm[0], norm[3], "" if norm[0] == "pass" else "殘差偏離常態，樣本較小時需保守解讀。")]
    text = (f"以{cov}為共變量進行單因子共變數分析。迴歸斜率同質性檢定{'達' if ps < .05 else '未達'}顯著，*F*({k - 1}, {n - 2 * k}) = {f2(Fs)}，{pt(ps)}，"
            f"{'不符合' if ps < .05 else '符合'}同質性假設。排除{cov}的影響後，不同{group}在{dv}上的差異{'達' if pv < .05 else '未達'}顯著，"
            f"*F*({k - 1}, {dfe}) = {f2(F)}，{pt(pv)}，淨 η² = {nz(eta)}。調整後平均數：" + "、".join(f"{a['group']} = {f2(a['mean'])}" for a in adj) + "。")
    if ps < .05:
        text += "因不符合迴歸斜率同質性假設，上述組間比較不宜直接解讀。"
    elif k > 2 and pv < .05:
        sig = [f"{q['a']}{'高於' if q['mean_diff'] > 0 else '低於'}{q['b']}（{pt(q['p'])}）" for q in pairs if q["p"] < .05]
        text += f"Bonferroni 事後比較顯示：{'；'.join(sig)}。" if sig else "Bonferroni 事後比較未發現任兩組間有顯著差異。"
    ys = {g: y[label == g] for g in names}
    xs = {g: x[label == g] for g in names}
    tables = [
        table("各組前後測與調整後平均數", [("g", group), ("n", "n", 1), ("pre", "前測 M"), ("psd", "前測 SD"), ("post", "後測 M"), ("sd", "後測 SD"), ("adj", "調整後 M"), ("se", "SE", 1), ("ci", "95% CI")],
              [{"g": a["group"], "n": str(len(ys[a["group"]])), "pre": f2(xs[a["group"]].mean()), "psd": f2(xs[a["group"]].std(ddof=1)),
                "post": f2(ys[a["group"]].mean()), "sd": f2(ys[a["group"]].std(ddof=1)), "adj": f2(a["mean"]), "se": f2(a["se"]),
                "ci": f"[{f2(a['mean'] - tcrit * a['se'])}, {f2(a['mean'] + tcrit * a['se'])}]"} for a in adj],
              f"{note} 調整後平均數以 {cov} = {f2(x.mean())} 估計。"),
        table("迴歸斜率同質性檢定", [("src", "來源"), ("f", "F", 1), ("df", "df", 1), ("p", "p", 1)],
              [{"src": f"{group} × {cov}", "f": f2(Fs), "df": f"{k - 1}, {n - 2 * k}", "p": fp(ps)}]),
        table("共變數分析摘要表", [("src", "來源"), ("ss", "SS", 1), ("df", "df", 1), ("ms", "MS", 1), ("f", "F", 1), ("p", "p", 1), ("es", "淨 η²")],
              [{"src": f"共變量（{cov}）", "ss": f2(ss_c), "df": "1", "ms": f2(ss_c), "f": f2(Fc), "p": fp(pc), "es": nz(etac)},
               {"src": f"組間（{group}）", "ss": f2(ss_g), "df": str(k - 1), "ms": f2(ss_g / (k - 1)), "f": f2(F), "p": fp(pv), "es": nz(eta)},
               {"src": "誤差", "ss": f2(full.ssr), "df": str(dfe), "ms": f2(mse), "f": "", "p": "", "es": ""}], "型 III 平方和。")]
    if k > 2:
        tables.append(table("事後比較（Bonferroni）", [("pair", "比較"), ("md", "調整後平均差"), ("se", "SE", 1), ("p", "p", 1)],
                            [{"pair": f"{q['a']} − {q['b']}", "md": f2(q["mean_diff"]), "se": f2(q["se"]), "p": fp(q["p"])} for q in pairs]))
    return result(tables, [{"type": "bar", "title": f"各組{dv}調整後平均數", "x": "name", "series": ["mean"],
                            "data": [{"name": a["group"], "mean": a["mean"]} for a in adj]}], checks, text,
                  {"F": F, "df_between": k - 1, "df_error": dfe, "p": pv, "partial_eta2": eta, "covariate_F": Fc, "covariate_p": pc,
                   "slope_F": Fs, "slope_p": ps, "levene_p": lp, "adjusted_means": adj, "posthoc": pairs, "n": n})
