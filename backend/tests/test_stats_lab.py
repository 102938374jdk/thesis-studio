"""lab／evidence 方法：對照 scipy、statsmodels、sklearn、手算公式與已知值；每種另測一個錯誤情況。"""
import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats as st
from scipy.optimize import curve_fit
from sklearn.metrics import roc_auc_score
from statsmodels.stats.anova import anova_lm
from statsmodels.stats.meta_analysis import combine_effects
from statsmodels.stats.weightstats import ttost_ind, ttost_paired

from app import stats as engine
from test_stats import run

ap = pytest.approx


def bad(df, kind, match, **params):
    with pytest.raises(engine.AnalysisError, match=match):
        engine.run(df, kind, params)


# ── lab ──────────────────────────────────────────────────────────────
def test_curve_fit_linear_and_quadratic():
    x = np.repeat([0.0, 1, 2, 4, 8], 3)
    y = 0.5 + 2 * x + np.random.default_rng(1).normal(0, .2, len(x))
    d = pd.DataFrame({"x": x, "y": y})
    s = run(d, "curve_fit", x="x", y="y")["stats"]
    ref = st.linregress(x, y)
    a, b = s["params"]["a（截距）"], s["params"]["b（斜率）"]
    assert (a["estimate"], b["estimate"], b["se"]) == (ap(ref.intercept), ap(ref.slope), ap(ref.stderr))
    assert s["r2"] == ap(ref.rvalue ** 2)
    sigma = np.sqrt(((y - ref.intercept - ref.slope * x) ** 2).sum() / (len(x) - 2))
    assert (s["lod"], s["loq"]) == (ap(3.3 * sigma / ref.slope), ap(10 * sigma / ref.slope))
    q = run(d, "curve_fit", x="x", y="y", model="quadratic")["stats"]["params"]
    assert [v["estimate"] for v in q.values()] == ap(list(np.polyfit(x, y, 2)[::-1]))
    bad(pd.DataFrame({"x": [1, 1, 1, 1], "y": [1, 2, 3, 4]}), "curve_fit", "常數", x="x", y="y")


@pytest.mark.parametrize("model,f,true", [
    ("exponential", lambda x, a, b: a * np.exp(b * x), (2.0, .3)),
    ("power", lambda x, a, b: a * x ** b, (3.0, .6)),
    ("michaelis", lambda x, v, k: v * x / (k + x), (10.0, 2.5)),
])
def test_curve_fit_two_parameter(model, f, true):
    x = np.linspace(.5, 10, 20)
    y = f(x, *true) * (1 + np.random.default_rng(2).normal(0, .02, len(x)))
    s = run(pd.DataFrame({"x": x, "y": y}), "curve_fit", x="x", y="y", model=model)["stats"]
    est, cov = curve_fit(f, x, y, p0=true)
    got = list(s["params"].values())
    assert [v["estimate"] for v in got] == ap(list(est), rel=1e-4)
    assert [v["se"] for v in got] == ap(list(np.sqrt(np.diag(cov))), rel=1e-3)


def test_curve_fit_logistic4_and_no_convergence(monkeypatch):
    f = lambda x, lo, hi, c, b: lo + (hi - lo) / (1 + (c / x) ** b)
    x = np.repeat([.01, .03, .1, .3, 1, 3, 10, 30, 100], 2)
    for true in ((5.0, 100.0, 2.0, 1.3), (100.0, 5.0, 2.0, 1.3)):  # 上升與下降曲線
        y = f(x, *true) + np.random.default_rng(3).normal(0, 1, len(x))
        s = run(pd.DataFrame({"x": x, "y": y}), "curve_fit", x="x", y="y", model="logistic4")["stats"]
        ref, _ = curve_fit(f, x, y, p0=true)
        assert [v["estimate"] for v in s["params"].values()] == ap(list(ref), rel=1e-4)
    bad(pd.DataFrame({"x": [-1, 1, 2, 3, 4, 5], "y": [1, 2, 3, 4, 5, 6]}), "curve_fit", "負數", x="x", y="y", model="logistic4")
    flat = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6], "y": [3, 3.01, 2.99, 3, 3.01, 2.99]})
    try:
        assert any(c["name"] == "曲線可信度" for c in engine.run(flat, "curve_fit", {"x": "x", "y": "y", "model": "logistic4"})["checks"])
    except engine.AnalysisError as e:  # 不同版本的最佳化器可能直接判定估不出來
        assert "收斂" in str(e) or "無法穩定" in str(e)

    def fail(*a, **k):
        raise RuntimeError("maxfev")

    monkeypatch.setattr("app.stats.lab.curve_fit", fail)
    bad(flat, "curve_fit", "沒有收斂", x="x", y="y", model="logistic4")


def test_factorial_anova():
    rng = np.random.default_rng(4)
    n = 70
    d = pd.DataFrame({"a": rng.choice(["x", "y"], n), "b": rng.choice(["p", "q", "r"], n), "c": rng.choice(["m", "n"], n)})
    d["v"] = rng.normal(0, 1, n) + (d.a == "x") + (d.b == "q") * .5
    r = run(d, "factorial_anova", dv="v", factors=["a", "b", "c"])["stats"]
    ref = anova_lm(smf.ols("v ~ C(a, Sum) * C(b, Sum) * C(c, Sum)", d).fit(), typ=3)
    for name, key in (("a", "C(a, Sum)"), ("a × b", "C(a, Sum):C(b, Sum)"), ("a × b × c", "C(a, Sum):C(b, Sum):C(c, Sum)")):
        assert r["effects"][name]["F"] == ap(ref.loc[key, "F"])
        ss = ref.loc[key, "sum_sq"]
        assert r["effects"][name]["partial_eta2"] == ap(ss / (ss + ref.loc["Residual", "sum_sq"]))
    main = run(d, "factorial_anova", dv="v", factors=["a", "b"], interaction=False)["stats"]["effects"]
    ref = anova_lm(smf.ols("v ~ C(a, Sum) + C(b, Sum)", d).fit(), typ=3)
    assert list(main) == ["a", "b"] and main["b"]["F"] == ap(ref.loc["C(b, Sum)", "F"])
    bad(d[~((d.a == "x") & (d.b == "p"))], "factorial_anova", "缺格", dv="v", factors=["a", "b"])


def test_roc():
    rng = np.random.default_rng(5)
    y = np.r_[np.ones(40), np.zeros(60)]
    x = np.round(rng.normal(y * 1.2, 1), 1)  # 四捨五入製造同分
    d = pd.DataFrame({"score": x, "sick": np.where(y == 1, "有", "無")})
    s = run(d, "roc", score="score", outcome="sick", positive="有")["stats"]
    assert s["auc"] == ap(roc_auc_score(y, x))
    pos, neg = x[y == 1], x[y == 0]
    psi = (pos[:, None] > neg[None, :]) + .5 * (pos[:, None] == neg[None, :])
    assert s["se"] == ap(np.sqrt(psi.mean(1).var(ddof=1) / 40 + psi.mean(0).var(ddof=1) / 60))
    j = [((pos >= c).mean() + (neg < c).mean() - 1) for c in np.unique(x)]
    assert s["youden"] == ap(max(j))
    c = s["cutoff"]
    assert s["sensitivity"] == ap((pos >= c).mean()) and s["ppv"] == ap((pos >= c).sum() / (x >= c).sum())
    low = run(d.assign(score=-x), "roc", score="score", outcome="sick", positive="有", direction="lower")["stats"]
    assert low["auc"] == ap(s["auc"]) and low["cutoff"] == ap(-c)
    bad(d, "roc", "找不到", score="score", outcome="sick", positive="是")


def test_method_agreement():
    a = np.array([10.0, 12, 15, 18, 20, 25, 30, 32])
    b = np.array([11.0, 12, 14, 19, 22, 24, 31, 35])
    s = run(pd.DataFrame({"a": a, "b": b}), "method_agreement", method_a="a", method_b="b")["stats"]
    diff = a - b
    n, m, sd = len(a), diff.mean(), diff.std(ddof=1)
    assert (s["bias"], s["loa_low"], s["loa_high"]) == (ap(m), ap(m - 1.96 * sd), ap(m + 1.96 * sd))
    half = st.t.ppf(.975, n - 1) * sd * np.sqrt(1 / n + 1.96 ** 2 / (2 * (n - 1)))
    assert s["loa_high_ci"][1] - s["loa_high"] == ap(half)
    assert s["slope"] == ap(np.polyfit((a + b) / 2, diff, 1)[0])
    bad(pd.DataFrame({"a": a, "b": a + 1}), "method_agreement", "完全相同", method_a="a", method_b="b")


def test_equivalence():
    rng = np.random.default_rng(6)
    d = pd.DataFrame({"g": np.repeat(["A", "B"], [40, 50]), "v": np.r_[rng.normal(50, 5, 40), rng.normal(50.5, 7, 50)]})
    s = run(d, "equivalence", dv="v", group="g", low=-3, high=3)["stats"]
    a, b = d.v[d.g == "A"].to_numpy(), d.v[d.g == "B"].to_numpy()
    p, lower, upper = ttost_ind(a, b, -3, 3, usevar="unequal")
    assert (s["p"], s["p_lower"], s["p_upper"]) == (ap(p), ap(lower[1]), ap(upper[1]))
    w = pd.DataFrame({"pre": a, "post": a + rng.normal(.2, 2, 40)})
    s = run(w, "equivalence", design="paired", pre="pre", post="post", low=-2, high=2)["stats"]
    assert s["p"] == ap(ttost_paired(w.post.to_numpy(), w.pre.to_numpy(), -2, 2)[0])
    assert s["ci_high"] == ap(s["mean_diff"] + st.t.ppf(.95, 39) * st.sem(w.post - w.pre))
    bad(w, "equivalence", "下限必須小於上限", design="paired", pre="pre", post="post", low=2, high=-2)


def test_survival():
    # Freireich 等 (1963) 白血病資料：6-MP 中位緩解期 23 週、對照組 8 週，log-rank χ² ≈ 16.8
    mp = [6, 6, 6, 6, 7, 9, 10, 10, 11, 13, 16, 17, 19, 20, 22, 23, 25, 32, 32, 34, 35]
    mp_e = [1, 1, 1, 0, 1, 0, 1, 0, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0]
    pl = [1, 1, 2, 2, 3, 4, 4, 5, 5, 8, 8, 8, 8, 11, 11, 12, 12, 15, 17, 22, 23]
    d = pd.DataFrame({"week": mp + pl, "relapse": mp_e + [1] * 21, "arm": ["6MP"] * 21 + ["control"] * 21})
    r = run(d, "survival", time="week", event="relapse", event_value="1", group="arm")
    s = r["stats"]
    assert s["groups"]["6MP"]["median"] == 23 and s["groups"]["control"]["median"] == 8
    assert s["logrank"]["chi2"] == ap(16.79, abs=.01)
    assert s["hr"]["control"]["hr"] == ap(np.exp(1.572), rel=.005)  # Efron 法教科書值 β ≈ 1.572
    sf = sm.SurvfuncRight(d.week[:21], d.relapse[:21])
    at = {row["name"]: row["6MP"] for row in r["figures"][0]["data"]}
    for t, v in zip(sf.surv_times, sf.surv_prob):
        assert at[t] == ap(v)
    assert run(d, "survival", time="week", event="relapse")["stats"]["logrank"] is None
    bad(d, "survival", "找不到", time="week", event="relapse", event_value="死亡")


def test_count_regression():
    rng = np.random.default_rng(8)
    n = 300
    x, days = rng.normal(0, 1, n), rng.integers(5, 30, n).astype(float)
    mu = np.exp(-2 + .4 * x) * days
    d = pd.DataFrame({"x": x, "days": days, "y": rng.poisson(mu), "z": rng.negative_binomial(1.5, 1.5 / (1.5 + mu))})
    s = run(d, "count_regression", dv="y", predictors=["x"], exposure="days")["stats"]
    ref = smf.glm("y ~ x", d, family=sm.families.Poisson(), exposure=d.days).fit()
    assert s["model"] == "poisson"
    assert s["coefficients"]["x"]["irr"] == ap(np.exp(ref.params["x"])) and s["coefficients"]["x"]["se"] == ap(ref.bse["x"])
    s = run(d, "count_regression", dv="z", predictors=["x"], exposure="days")["stats"]
    ref = smf.negativebinomial("z ~ x", d, exposure=d.days).fit(disp=0, method="bfgs", maxiter=500)
    assert s["model"] == "negbin" and s["coefficients"]["x"]["irr"] == ap(np.exp(ref.params["x"]), rel=1e-4)
    assert s["alpha"] == ap(ref.params["alpha"], rel=1e-3)
    bad(d.assign(y=d.y + .5), "count_regression", "整數", dv="y", predictors=["x"])


def test_paired_proportion():
    # 配對表 前通過後通過 20、通過→未通過 5、未通過→通過 15、皆未通過 10
    pre = [1] * 25 + [0] * 25
    post = [1] * 20 + [0] * 5 + [1] * 15 + [0] * 10
    d = pd.DataFrame({"pre": pre, "post": post})
    s = run(d, "paired_proportion", columns=["pre", "post"])["stats"]
    assert s["exact"] and s["p"] == ap(st.binomtest(5, 20).pvalue) and s["diff"] == ap(.2)
    big = pd.concat([d] * 3, ignore_index=True)
    s = run(big, "paired_proportion", columns=["pre", "post"])["stats"]
    assert not s["exact"] and s["chi2"] == ap((abs(15 - 45) - 1) ** 2 / 60)
    X = np.random.default_rng(9).integers(0, 2, (40, 3))
    s = run(pd.DataFrame(X, columns=list("abc")), "paired_proportion", columns=list("abc"))["stats"]
    col, row, N = X.sum(0), X.sum(1), X.sum()
    q = 2 * (3 * (col ** 2).sum() - N ** 2) / (3 * N - (row ** 2).sum())
    assert s["q"] == ap(q) and s["p"] == ap(st.chi2.sf(q, 2))
    bad(d.assign(post=2), "paired_proportion", "兩種值", columns=["pre", "post"])


def test_randomize():
    r = run(None, "randomize", n=40, groups="甲，乙", block=4, seed=11)["stats"]
    assert r["counts"] == {"甲": 20, "乙": 20}
    assert all(r["assignment"][i:i + 4].count("甲") == 2 for i in range(0, 40, 4))
    assert run(None, "randomize", n=40, groups="甲,乙", block=4, seed=11)["stats"]["assignment"] == r["assignment"]
    assert run(None, "randomize", n=40, groups="甲,乙", block=4, seed=12)["stats"]["assignment"] != r["assignment"]
    c = run(None, "randomize", n=10, groups="a,b,c")["stats"]["counts"]
    assert sorted(c.values()) == [3, 3, 4]
    bad(None, "randomize", "倍數", n=40, groups="甲,乙", block=5)
    bad(None, "randomize", "1000", n=1001)


# ── evidence ─────────────────────────────────────────────────────────
def test_single_case():
    d = pd.DataFrame({"s": [2, 3, 2, 4, 3, 4, 6, 7, 8, 9, 5, 4, 4, 3, 3, 7, 8, 9, 9, 10],
                      "phase": ["A"] * 5 + ["B"] * 5 + ["A"] * 5 + ["B"] * 5})
    r = run(d, "single_case", score="s", phase="phase")
    s = r["stats"]
    assert list(s["phases"]) == ["A1", "B1", "A2", "B2"] and s["phases"]["B1"]["mean"] == ap(6.8)
    first = s["comparisons"][0]
    a, b = d.s[:5].to_numpy(), d.s[5:10].to_numpy()
    assert [x["from"] for x in s["comparisons"]] == ["A1", "A2"]
    assert first["pnd"] == ap(np.mean(b > a.max()) * 100)
    assert first["nap"] == ap(st.mannwhitneyu(b, a).statistic / 25)
    assert r["figures"][0]["series"] == ["A1", "B1", "A2", "B2"]
    assert run(d, "single_case", score="s", phase="phase", direction="decrease")["stats"]["comparisons"][0]["nap"] == ap(1 - first["nap"])
    bad(d.assign(phase="A"), "single_case", "只有一個階段", score="s", phase="phase")


def test_interrupted_ts():
    rng = np.random.default_rng(10)
    t = np.arange(1, 25)
    post = (t >= 13).astype(float)
    y = 10 + .5 * t - 4 * post - .3 * post * (t - 13) + rng.normal(0, .5, 24)
    d = pd.DataFrame({"t": t, "y": y}).sample(frac=1, random_state=1)
    s = run(d, "interrupted_ts", time="t", value="y", start="13")["stats"]
    X = np.column_stack([np.ones(24), t, post, post * (t - 13)])
    ref = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": s["lags"], "use_correction": True})
    assert s["coefficients"]["水準變化"]["b"] == ap(ref.params[2]) and s["coefficients"]["斜率變化"]["se"] == ap(ref.bse[3])
    e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    assert s["durbin_watson"] == ap((np.diff(e) ** 2).sum() / (e ** 2).sum())
    months = [f"{2022 + i // 12}-{i % 12 + 1:02d}" for i in range(24)]
    m = run(pd.DataFrame({"t": months, "y": y}), "interrupted_ts", time="t", value="y", start="2023-01")["stats"]
    assert m["coefficients"]["水準變化"]["b"] == ap(ref.params[2])
    bad(d, "interrupted_ts", "至少要 3", time="t", value="y", start="2")


def test_meta_analysis():
    y = np.array([.10, .30, .35, .65, .45, .15])
    se = np.array([.12, .10, .20, .15, .25, .08])
    d = pd.DataFrame({"study": list("ABCDEF"), "es": y, "se": se, "v": se ** 2})
    s = run(d, "meta_analysis", study="study", effect="es", se="se")["stats"]
    ref = combine_effects(y, se ** 2, method_re="dl")
    assert (s["pooled"], s["tau2"], s["q"]) == (ap(ref.mean_effect_re), ap(ref.tau2), ap(ref.q))
    assert s["i2"] == ap(max(0, (ref.q - 5) / ref.q))
    half = st.t.ppf(.975, 4) * np.sqrt(ref.tau2 + ref.sd_eff_w_re ** 2)
    assert s["pred_high"] == ap(ref.mean_effect_re + half)
    egger = sm.OLS(y / se, sm.add_constant(1 / se)).fit()
    assert s["egger"]["p"] == ap(egger.pvalues[0])
    f = run(d, "meta_analysis", study="study", effect="es", variance="v", model="fixed", log_ratio=True)
    assert f["stats"]["pooled"] == ap(np.exp(ref.mean_effect_fe)) and f["figures"][0]["log"]
    assert any(c["name"] == "發表偏誤" and "少於 10" in c["detail"] for c in f["checks"])
    bad(d, "meta_analysis", "剛好選一個", study="study", effect="es", se="se", variance="v")


def test_delphi():
    X = np.random.default_rng(12).integers(2, 6, (12, 5))
    d = pd.DataFrame(X, columns=[f"i{k}" for k in range(5)])
    s = run(d, "delphi", items=list(d.columns))["stats"]
    chi = st.friedmanchisquare(*X.T).statistic  # 同分校正後 χ² = m(n−1)W
    assert s["w"] == ap(chi / (12 * 4))
    x = X[:, 0]
    q1, q3 = np.percentile(x, [25, 75])
    item = s["items"]["i0"]
    assert (item["qd"], item["agreement"]) == (ap((q3 - q1) / 2), ap(np.mean(x >= 4)))
    assert item["cv"] == ap(x.std(ddof=1) / x.mean())
    sure = run(d.assign(i0=5), "delphi", items=list(d.columns))["stats"]["items"]["i0"]
    assert sure["verdict"] == "達成共識"
    bad(d, "delphi", "超出範圍", items=list(d.columns), max_score=4)


def test_ahp():
    # 完全一致的矩陣：A:B=2、A:C=4、B:C=2 → 權重 4/7、2/7、1/7，CR = 0
    d = pd.DataFrame({"A:B": [2], "A：C": [4], "B:C": [2]})
    s = run(d, "ahp", columns=list(d.columns))["stats"]
    assert list(s["weights"].values()) == ap([4 / 7, 2 / 7, 1 / 7]) and s["cr"] == ap(0, abs=1e-9)
    two = pd.DataFrame({"A:B": ["3", "5"], "A:C": ["1/3", "1"], "B:C": ["1/5", "1/3"]})
    s = run(two, "ahp", columns=list(two.columns))["stats"]
    A = np.ones((3, 3))
    for (i, j), v in zip(((0, 1), (0, 2), (1, 2)), (np.sqrt(15), np.sqrt(1 / 3), np.sqrt(1 / 15))):
        A[i, j], A[j, i] = v, 1 / v
    g = np.prod(A, axis=1) ** (1 / 3)  # 3×3 矩陣的幾何平均法與特徵向量法相同
    assert list(s["weights"].values()) == ap(list(g / g.sum()))
    lam = float((A @ (g / g.sum()) / (g / g.sum())).mean())
    assert (s["lambda_max"], s["cr"]) == (ap(lam), ap((lam - 3) / 2 / .58))
    bad(d, "ahp", "B:C", columns=["A:B", "A：C"])
    bad(d.assign(**{"B:C": ["很重要"]}), "ahp", "看不懂", columns=list(d.columns))


def test_sus():
    cols = [f"q{i}" for i in range(1, 11)]
    best = [5, 1] * 5
    d = pd.DataFrame([best, [3] * 10, [4, 2] * 5, [4, 1, 5, 2, 4, 2, 5, 1, 4, 3]], columns=cols)
    s = run(d, "sus", columns=cols)["stats"]
    assert s["scores"] == [100, 50, 75, 82.5]
    ref = st.ttest_1samp(s["scores"], 68)
    assert (s["t"], s["p"]) == (ap(ref.statistic), ap(ref.pvalue))
    bad(d, "sus", "10 題", columns=cols[:9])


def test_new_kinds_registered():
    new = {"curve_fit", "factorial_anova", "roc", "method_agreement", "equivalence", "survival", "count_regression",
           "paired_proportion", "randomize", "single_case", "interrupted_ts", "meta_analysis", "delphi", "ahp", "sus"}
    assert new <= set(engine.REGISTRY) and not engine.REGISTRY["randomize"].needs_dataset
