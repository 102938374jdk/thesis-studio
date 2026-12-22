"""引擎數值正確性：對照 scipy／statsmodels 直接計算與 G*Power 已知值。"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import statsmodels.formula.api as smf
from scipy import stats as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "samples"))
from make_survey import make  # noqa: E402

from app import stats as engine  # noqa: E402
from app.stats import plain  # noqa: E402

SCALES = {"自我效能": ["se1", "se2", "se3", "se4_r", "se5"], "工作壓力": ["st1", "st2", "st3", "st4", "st5_r"],
          "職業倦怠": [f"bo{i}" for i in range(1, 6)], "社會支持": [f"ss{i}" for i in range(1, 5)]}


@pytest.fixture(scope="module")
def df():
    d = make().astype({f"se{i}": float for i in range(1, 6)})
    for c in d.columns:
        if str(d[c].dtype) == "Int64":
            d[c] = d[c].astype(float)
    d["se4_r"], d["st5_r"] = 6 - d["se4"], 6 - d["st5"]
    for prefix, name in (("se", "自我效能"), ("st", "工作壓力"), ("bo", "職業倦怠"), ("ss", "社會支持")):
        d[name] = d[SCALES[name]].mean(axis=1)
    return d


def run(df, kind, **params):
    res = engine.run(df, kind, params)
    json.dumps(res, allow_nan=False)  # 不可含 NaN／Infinity
    p = plain.explain(kind, engine.base.validate(df, engine.REGISTRY[kind].params, params), res)
    assert p and p["answer"] and all(p["points"]) and "None" not in str(p) and "nan" not in str(p)  # 每種分析都要有白話解讀
    assert set(res) == {"tables", "figures", "checks", "text", "stats"}
    for c in res["checks"]:  # 建議的替代方案必須能直接執行
        if c["alternative"]:
            engine.run(df, c["alternative"]["kind"], c["alternative"]["params"])
    return res


def test_registry_has_all_kinds():
    expected = ("descriptives frequencies reliability efa correlation regression hierarchical_regression paired_t wilcoxon "
                "independent_t mannwhitney anova ancova kruskal chi_square assumptions power cfa mediation moderation multilevel sem cluster "
                "item_analysis one_sample_t rm_anova friedman two_way_anova mixed_anova group_differences manova logistic "
                "partial_correlation multiple_response goodness_of_fit rater_agreement common_method curve_fit factorial_anova roc method_agreement equivalence survival count_regression paired_proportion randomize single_case interrupted_ts meta_analysis delphi ahp sus data_check")
    assert set(engine.REGISTRY) == set(expected.split())


def test_descriptives_and_frequencies(df):
    s = run(df, "descriptives", columns=["years"], group="gender")["stats"]
    for g, x in df.groupby("gender")["years"]:
        assert s[f"{g}|years"]["mean"] == pytest.approx(x.mean())
        assert s[f"{g}|years"]["sd"] == pytest.approx(x.std())
    assert run(df, "frequencies", columns=["gender"])["stats"]["gender"] == df["gender"].value_counts().to_dict()


def test_alpha_by_hand(df):
    tiny = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": [2, 2, 3, 5, 5], "c": [1, 3, 3, 4, 4]})
    # 題目變異 2.5、2.3、1.5；總分 4,7,9,13,14 的變異 17.3
    alpha = 1.5 * (1 - 6.3 / 17.3)
    assert run(tiny, "reliability", columns=["a", "b", "c"])["stats"]["alpha"] == pytest.approx(alpha)
    r = run(df, "reliability", columns=SCALES["自我效能"])
    assert r["stats"]["alpha"] > .7 and abs(r["stats"]["omega"] - r["stats"]["alpha"]) < .05
    bad = run(df, "reliability", columns=["se1", "se2", "se3", "se4", "se5"])
    assert any(c["name"] == "題項方向" and c["status"] == "fail" for c in bad["checks"])


def test_efa(df):
    items = [c for v in SCALES.values() for c in v]
    r = run(df, "efa", columns=items, n_factors=4)
    assert r["stats"]["kmo"] > .7 and r["stats"]["bartlett_p"] < .001
    L = r["stats"]["loadings"]
    main = lambda c: int(np.argmax(np.abs(L[c])))
    assert len({main(c) for c in SCALES["社會支持"]}) == 1
    R = df[items].dropna().corr().to_numpy()
    n = len(df[items].dropna())
    assert r["stats"]["bartlett_chi2"] == pytest.approx(-(n - 1 - (2 * len(items) + 5) / 6) * np.linalg.slogdet(R)[1])


@pytest.mark.parametrize("method,fn", [("pearson", st.pearsonr), ("spearman", st.spearmanr), ("kendall", st.kendalltau)])
def test_correlation(df, method, fn):
    d = df[["自我效能", "職業倦怠"]].dropna()
    r = run(df, "correlation", columns=list(d.columns), method=method)
    assert r["stats"]["pairs"][0]["r"] == pytest.approx(fn(d.iloc[:, 0], d.iloc[:, 1])[0])
    assert r["stats"]["n"] == len(d)


def test_regression_and_hierarchical(df):
    d = df[["職業倦怠", "自我效能", "工作壓力", "years"]].dropna()
    ref = smf.ols("Q('職業倦怠') ~ Q('自我效能') + Q('工作壓力')", d).fit()
    r = run(df.loc[d.index], "regression", dv="職業倦怠", predictors=["自我效能", "工作壓力"])
    assert r["stats"]["r2"] == pytest.approx(ref.rsquared)
    assert r["stats"]["coefficients"]["自我效能"]["b"] == pytest.approx(ref.params.iloc[1])
    h = run(df, "hierarchical_regression", dv="職業倦怠",
            blocks={"控制": ["years"], "心理變項": ["自我效能", "工作壓力"]})
    r1 = smf.ols("Q('職業倦怠') ~ years", d).fit().rsquared
    r2 = smf.ols("Q('職業倦怠') ~ years + Q('自我效能') + Q('工作壓力')", d).fit().rsquared
    assert h["stats"]["steps"][1]["delta_r2"] == pytest.approx(r2 - r1)


def test_paired_and_wilcoxon(df):
    d = df[["pre_burnout", "post_burnout"]].dropna()
    ref = st.ttest_rel(d.post_burnout, d.pre_burnout)
    r = run(df, "paired_t", pre="pre_burnout", post="post_burnout")
    assert r["stats"]["t"] == pytest.approx(ref.statistic) and r["stats"]["p"] == pytest.approx(ref.pvalue)
    diff = d.post_burnout - d.pre_burnout
    assert r["stats"]["dz"] == pytest.approx(diff.mean() / diff.std())
    w = run(df, "wilcoxon", pre="pre_burnout", post="post_burnout")
    assert w["stats"]["p"] == pytest.approx(st.wilcoxon(d.post_burnout, d.pre_burnout).pvalue)


def test_two_groups(df):
    a = df[df.gender == "女"]["職業倦怠"].dropna()
    b = df[df.gender == "男"]["職業倦怠"].dropna()
    r = run(df, "independent_t", dv="職業倦怠", group="gender", group_a="女", group_b="男")
    ref = st.ttest_ind(a, b, equal_var=not r["stats"]["welch"])
    assert r["stats"]["t"] == pytest.approx(ref.statistic) and r["stats"]["p"] == pytest.approx(ref.pvalue)
    u = run(df, "mannwhitney", dv="職業倦怠", group="gender", group_a="女", group_b="男")
    assert u["stats"]["U"] == pytest.approx(st.mannwhitneyu(a, b).statistic)


def test_welch_when_heterogeneous():
    rng = np.random.default_rng(1)
    d = pd.DataFrame({"g": ["a"] * 40 + ["b"] * 40 + ["c"] * 40,
                      "y": np.r_[rng.normal(0, 1, 40), rng.normal(1, 6, 40), rng.normal(0, 1, 40)]})
    r = run(d, "independent_t", dv="y", group="g", group_a="a", group_b="b")
    assert r["stats"]["welch"] and r["stats"]["p"] == pytest.approx(
        st.ttest_ind(d.y[:40], d.y[40:80], equal_var=False).pvalue)
    an = run(d, "anova", dv="y", group="g")
    assert "welch_F" in an["stats"] and any("Games" in t["title"] for t in an["tables"])


def test_anova_kruskal_chi(df):
    d = df[["職業倦怠", "school"]].dropna()
    groups = [g["職業倦怠"].to_numpy() for _, g in d.groupby("school")]
    a = run(df, "anova", dv="職業倦怠", group="school")
    assert a["stats"]["F"] == pytest.approx(st.f_oneway(*groups).statistic)
    k = run(df, "kruskal", dv="職業倦怠", group="school")
    assert k["stats"]["H"] == pytest.approx(st.kruskal(*groups).statistic)
    c = run(df, "chi_square", row="gender", col="school")
    assert c["stats"]["chi2"] == pytest.approx(st.chi2_contingency(pd.crosstab(df.gender, df.school), correction=False)[0])


def test_assumptions_suggests_alternative():
    rng = np.random.default_rng(3)
    d = pd.DataFrame({"g": ["a", "b"] * 40, "y": rng.exponential(1, 80) ** 2})
    r = run(d, "assumptions", columns=["y"], group="g")
    assert any(c["alternative"] and c["alternative"]["kind"] == "mannwhitney" for c in r["checks"])


def power(**kw):
    return run(None, "power", **kw)["stats"]


def test_power_matches_gpower():
    assert power(test="ttest_ind", effect=.5)["n"] == 64
    assert power(test="ttest_paired", effect=.5)["n"] == 34
    assert power(test="correlation", effect=.3)["n"] in (84, 85)
    assert power(test="regression", effect=.15, predictors=3)["n"] == 77
    assert power(test="anova", effect=.25, groups=3)["n"] == 159
    assert power(test="ttest_ind", mode="posthoc", effect=.5, n=64)["power"] == pytest.approx(.8015, abs=1e-3)
    assert power(test="ttest_ind", mode="sensitivity", n=64)["effect"] == pytest.approx(.4991, abs=1e-3)


def test_cfa(df):
    r = run(df, "cfa", factors=SCALES)
    s = r["stats"]
    assert s["df"] == 146 and s["cfi"] > .9 and s["rmsea"] < .08 and 0 < s["srmr"] < .08
    f = s["factors"]["社會支持"]
    lam = np.array(list(f["loadings"].values()))
    assert f["ave"] == pytest.approx((lam ** 2).mean())
    assert f["cr"] == pytest.approx(lam.sum() ** 2 / (lam.sum() ** 2 + (1 - lam ** 2).sum()))
    assert s["factor_correlations"] and r["figures"][0]["edges"]
    assert 0 <= s["cfi"] <= 1


def test_mediation(df):
    r = run(df, "mediation", x="社會支持", m="自我效能", y="職業倦怠", n_boot=500)
    s = r["stats"]
    assert s["indirect"] == pytest.approx(s["c"] - s["c_prime"])
    assert s["ci_high"] < 0 and s["significant"]
    again = run(df, "mediation", x="社會支持", m="自我效能", y="職業倦怠", n_boot=500)["stats"]
    assert again["ci_low"] == s["ci_low"]


def test_moderation(df):
    d = df[["職業倦怠", "工作壓力", "社會支持"]].dropna().copy()
    d["x"], d["w"] = d["工作壓力"] - d["工作壓力"].mean(), d["社會支持"] - d["社會支持"].mean()
    ref = smf.ols("Q('職業倦怠') ~ x * w", d).fit()
    r = run(df, "moderation", x="工作壓力", w="社會支持", y="職業倦怠")
    assert r["stats"]["interaction_p"] == pytest.approx(ref.pvalues["x:w"])
    mean_slope = r["stats"]["simple_slopes"][1]
    assert mean_slope["slope"] == pytest.approx(ref.params["x"])


def test_multilevel(df):
    r = run(df, "multilevel", dv="職業倦怠", cluster="school", predictors=["自我效能"])
    s = r["stats"]
    d = df[["職業倦怠", "school"]].dropna()
    ref = smf.mixedlm("Q('職業倦怠') ~ 1", d, groups=d["school"]).fit()
    tau = float(ref.cov_re.iloc[0, 0])
    assert s["icc"] == pytest.approx(tau / (tau + ref.scale), abs=1e-3)
    assert 0 < s["icc"] < 1 and s["n_groups"] == 10


@pytest.mark.parametrize("seed,sd", [(3, .6), (4, .6), (5, 1.5), (6, .3)])
def test_multilevel_matches_closed_form(seed, sd):
    """平衡設計的 REML 等於 ANOVA 公式解，可獨立驗證最佳化沒有停在錯誤解。"""
    rng = np.random.default_rng(seed)
    k, m = 20, 15
    g = np.repeat(np.arange(k), m)
    d = pd.DataFrame({"y": 2 + rng.normal(0, sd, k)[g] + rng.normal(size=k * m), "g": g})
    means = d.groupby("g")["y"].mean()
    msb = m * means.var()
    msw = ((d["y"] - means.to_numpy()[g]) ** 2).sum() / (k * (m - 1))
    tau = max(0, (msb - msw) / m)
    s = run(d, "multilevel", dv="y", cluster="g")["stats"]
    assert s["tau00"] == pytest.approx(tau, abs=2e-3) and s["sigma2"] == pytest.approx(msw, abs=2e-3)


def test_insignificant_text_says_so():
    rng = np.random.default_rng(7)
    d = pd.DataFrame({"a": rng.normal(size=60), "b": rng.normal(size=60)})
    assert "未達顯著" in run(d, "correlation", columns=["a", "b"])["text"]


@pytest.mark.parametrize("kind,params,msg", [
    ("reliability", {"columns": ["gender", "se1"]}, "不是數值欄"),
    ("correlation", {"columns": ["se1", "const"]}, "常數"),
    ("correlation", {"columns": ["se1", "nope"]}, "不存在"),
    ("regression", {"dv": "se1"}, "缺少必要參數"),
    ("regression", {"dv": "se1", "predictors": ["se2", "se2x"]}, "完全共線"),
    ("independent_t", {"dv": "se1", "group": "school"}, "組"),
    ("cfa", {"factors": {"f": ["se1", "se2"]}}, "至少需要"),
    ("multilevel", {"dv": "se1", "cluster": "id"}, "1 筆"),
    ("efa", {"columns": ["se1", "se2", "se2x"]}, "奇異"),
    ("power", {"test": "correlation", "effect": 2}, "效果量"),
    ("nope", {}, "不支援"),
])
def test_errors(df, kind, params, msg):
    d = df.assign(const=1.0, se2x=df["se2"] * 2)
    with pytest.raises(engine.AnalysisError, match=msg):
        engine.run(d, kind, params)


def test_small_sample():
    with pytest.raises(engine.AnalysisError, match="有效樣本"):
        engine.run(pd.DataFrame({"a": [1.0, np.nan], "b": [2.0, 1.0]}), "correlation", {"columns": ["a", "b"]})


def test_efa_oblimin_recovers_correlated_factors():
    rng = np.random.default_rng(1)
    f = rng.multivariate_normal([0, 0], [[1, .5], [.5, 1]], 3000)
    d = pd.DataFrame({f"{n}{i}": .8 * f[:, j] + .6 * rng.normal(size=3000) for j, n in enumerate("ab") for i in range(4)})
    from app import stats

    s = stats.run(d, "efa", {"columns": list(d), "n_factors": 2, "rotation": "oblimin"})["stats"]
    assert abs(abs(np.asarray(s["factor_corr"])[0, 1]) - .5) < .08
    L = np.abs(np.asarray(list(s["loadings"].values())))
    assert np.allclose(L.max(axis=1), .8, atol=.08) and (L.min(axis=1) < .1).all()


def _classes(seed=3, gain=6.0, slope_b=.8, k=2, n=30):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(k):
        pre = rng.normal(60 + 3 * i, 10, n)
        slope = slope_b if i else .8
        rows += [{"班級": "甲乙丙"[i], "前測": a, "後測": 20 + slope * (a - 60) + 50 + gain * i + e} for a, e in zip(pre, rng.normal(0, 5, n))]
    return pd.DataFrame(rows)


@pytest.mark.parametrize("k", [2, 3])
def test_ancova_matches_statsmodels(k):
    from statsmodels.stats.anova import anova_lm

    d = _classes(k=k)
    r = run(d, "ancova", dv="後測", group="班級", covariate="前測")
    e = d.rename(columns={"班級": "g", "前測": "x", "後測": "y"})
    fit = smf.ols("y ~ C(g) + x", e).fit()
    ref, inter = anova_lm(fit, typ=2), anova_lm(smf.ols("y ~ C(g) * x", e).fit(), typ=2)
    s = r["stats"]
    assert s["F"] == pytest.approx(ref.loc["C(g)", "F"]) and s["p"] == pytest.approx(ref.loc["C(g)", "PR(>F)"])
    assert s["covariate_F"] == pytest.approx(ref.loc["x", "F"])
    assert s["slope_F"] == pytest.approx(inter.loc["C(g):x", "F"]) and s["slope_p"] == pytest.approx(inter.loc["C(g):x", "PR(>F)"])
    at = fit.get_prediction(pd.DataFrame({"g": sorted(e.g.unique()), "x": e.x.mean()}))
    got = {a["group"]: a for a in s["adjusted_means"]}
    assert [got[g]["mean"] for g in sorted(got)] == pytest.approx(list(at.predicted_mean))
    assert [got[g]["se"] for g in sorted(got)] == pytest.approx(list(at.se_mean))
    if k == 2:
        assert s["posthoc"][0]["p"] == pytest.approx(s["p"])


def test_ancova_plain_direction_and_slope_warning():
    up = run(_classes(), "ancova", dv="後測", group="班級", covariate="前測")
    p = {"dv": "後測", "group": "班級", "covariate": "前測"}
    assert "「乙」的後測比「甲」高" in plain.explain("ancova", p, up)["answer"]
    bad = run(_classes(slope_b=-.8), "ancova", dv="後測", group="班級", covariate="前測")
    assert bad["checks"][0]["status"] == "fail" and "先不要下結論" in plain.explain("ancova", p, bad)["answer"]


def test_plain_direction_matches_data():
    d = pd.DataFrame({"g": ["a"] * 20 + ["b"] * 20, "pre": np.arange(40.) % 7, "y": np.r_[np.arange(20.) % 5, np.arange(20.) % 5 + 9]})
    d["post"] = d.pre - 3 + np.arange(40) % 2
    for kind, p, want in (("independent_t", {"dv": "y", "group": "g"}, "「b」的y比「a」高"), ("mannwhitney", {"dv": "y", "group": "g"}, "「b」的y比「a」高"),
                          ("paired_t", {"pre": "pre", "post": "post"}, "比「pre」低"), ("wilcoxon", {"pre": "pre", "post": "post"}, "比「pre」低")):
        assert want in plain.explain(kind, p, run(d, kind, **p))["answer"], kind
    assert plain.explain("anova", {"dv": "y"}, {"stats": {}, "figures": []}) is None  # 舊結果欄位不齊時不顯示


def _latent(n=1500, a=.6, b=.5, c=.2, seed=5):
    """已知標準化路徑：A→B = a，B→C = b，A→C = c；每個變項 3 個指標，負荷量 .8。"""
    rng = np.random.default_rng(seed)
    A = rng.normal(size=n)
    B = a * A + rng.normal(size=n) * np.sqrt(1 - a * a)
    C = b * B + c * A + rng.normal(size=n) * np.sqrt(1 - b * b - c * c - 2 * a * b * c)
    return pd.DataFrame({f"{k}{i}": .8 * v + .6 * rng.normal(size=n) for k, v in (("甲", A), ("乙", B), ("丙", C)) for i in range(3)})


LAT = {k: [f"{k}{i}" for i in range(3)] for k in "甲乙丙"}


def test_sem_recovers_known_model_and_equals_cfa():
    d = _latent()
    s = run(d, "sem", latents=LAT)["stats"]
    beta = {(q["from"], q["to"]): q["beta"] for q in s["paths"]}
    assert beta["甲", "乙"] == pytest.approx(.6, abs=.06) and beta["乙", "丙"] == pytest.approx(.5, abs=.08) and beta["甲", "丙"] == pytest.approx(.2, abs=.08)
    # 所有路徑都畫的模型與 CFA 等價：適配相同，係數可由構面相關解出
    c = run(d, "cfa", factors=LAT)["stats"]
    assert s["df"] == c["df"] == 24 and s["chi2"] == pytest.approx(c["chi2"], rel=1e-3) and s["cfi"] == pytest.approx(c["cfi"], abs=1e-4)
    r = {frozenset((q["a"], q["b"])): q["r"] for q in c["factor_correlations"]}
    ab, bc, ac = (r[frozenset(x)] for x in ("甲乙", "乙丙", "甲丙"))
    want = np.linalg.solve([[1, ab], [ab, 1]], [ac, bc])
    assert [beta["甲", "丙"], beta["乙", "丙"]] == pytest.approx(list(want), abs=2e-3)
    e = next(q for q in s["effects"] if q["indirect"] is not None)
    assert e["indirect"] == pytest.approx(beta["甲", "乙"] * beta["乙", "丙"]) and e["total"] == pytest.approx(e["direct"] + e["indirect"])
    assert e["total"] == pytest.approx(ac, abs=2e-3) and e["significant"] and e["ci_low"] < e["indirect_raw"] < e["ci_high"]
    assert s["r2"]["丙"] == pytest.approx(want @ [ac, bc], abs=3e-3)
    assert .95 < s["gfi"] <= 1 and s["agfi"] < s["gfi"] and .95 < s["nfi"] <= 1


def test_sem_custom_paths_and_errors():
    d = _latent()
    s = run(d, "sem", latents=LAT, paths="甲→乙, 乙→丙")["stats"]
    assert s["df"] == 25 and [q["direct"] for q in s["effects"] if q["from"] == "甲" and q["to"] == "丙"] == [None]
    two = run(d, "sem", latents=LAT, paths="甲>丙；乙>丙")["stats"]  # 兩個原因可以相關
    assert two["df"] == 24 and all(q["indirect"] is None for q in two["effects"])
    for paths, msg in (("甲→乙→甲", "繞成一圈"), ("甲→丁", "看不懂路徑"), ("甲→乙", "沒有連到")):
        with pytest.raises(engine.AnalysisError, match=msg):
            engine.run(d, "sem", {"latents": LAT, "paths": paths})


def test_sem_no_effect_and_bad_fit_are_reported():
    d = _latent(n=400, b=0, c=.5)
    r = run(d, "sem", latents=LAT)
    assert not next(q for q in r["stats"]["effects"] if q["indirect"] is not None)["significant"] and "未達顯著" in r["text"]
    mixed = {"一": ["甲0", "乙1", "丙2"], "二": ["乙0", "丙1", "甲2"]}
    bad = run(_latent(), "sem", latents=mixed)
    assert any(c["status"] == "fail" for c in bad["checks"]) and "大致相符" not in plain.explain("sem", {}, bad)["answer"]


@pytest.mark.parametrize("method", ["ward", "kmeans"])
def test_cluster_recovers_groups(method):
    rng = np.random.default_rng(0)
    truth = np.repeat([0, 1, 2], 40)
    d = pd.DataFrame(np.array([[0, 0], [8, 1], [4, 9]])[truth] + rng.normal(size=(120, 2)), columns=["x", "y"])
    s = run(d, "cluster", columns=["x", "y"], method=method)["stats"]
    assert s["k"] == 3 and s["silhouette"] > .6 and pd.crosstab(truth, s["membership"]).max(axis=1).tolist() == [40] * 3
    assert run(d, "cluster", columns=["x", "y"], method=method, k=2)["stats"]["k"] == 2


def test_cluster_by_unit_and_errors(df):
    d = pd.DataFrame({"區": np.repeat(list("ABCDEFGH"), 10), "x": np.repeat([1, 1.1, 1.2, 1, 5, 5.1, 5.2, 5], 10) + np.tile(np.linspace(-.3, .3, 10), 8)})
    d["y"] = d.x * 2 + np.tile([.1, -.1], 40)
    r = run(d, "cluster", columns=["x", "y"], unit="區")
    s = r["stats"]
    assert s["n"] == 8 and s["k"] == 2 and [c["members"] for c in s["clusters"]] == [list("EFGH"), list("ABCD")]
    fig = r["figures"][1]
    assert fig["type"] == "dendrogram" and sorted(fig["leaves"]) == list("ABCDEFGH") and len(fig["links"]) == 7 and 0 < fig["cut"] < fig["max"]
    big = run(pd.concat([df] * 1), "cluster", columns=["自我效能", "工作壓力"])
    assert len(big["figures"][1]["leaves"]) <= 40
    for p, msg in (({"columns": ["x"], "unit": "區", "k": 9}, "群數必須"), ({"columns": ["x"], "unit": "x"}, "不可同時")):
        with pytest.raises(engine.AnalysisError, match=msg):
            engine.run(d, "cluster", p)
