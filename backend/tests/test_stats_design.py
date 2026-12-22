"""design／survey 方法與新轉換：對照 scipy、statsmodels、sklearn、手算與教科書已知值。"""
import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats as st
from sklearn.metrics import cohen_kappa_score
from statsmodels.multivariate.manova import MANOVA
from statsmodels.stats.anova import AnovaRM, anova_lm
from statsmodels.stats.inter_rater import aggregate_raters, fleiss_kappa

from app import stats as engine
from app.stats import data, plain
from test_stats import run

ap = pytest.approx


@pytest.fixture(scope="module")
def d():
    rng = np.random.default_rng(7)
    n = 90
    g = np.repeat(["甲", "乙", "丙"], [25, 30, 35])
    h = np.array(["男", "女"])[rng.integers(0, 2, n)]
    base = rng.normal(3, .6, n)
    d = pd.DataFrame({"g": g, "h": h, "id": np.arange(n)})
    d["t1"] = base + rng.normal(0, .3, n)
    d["t2"] = base + rng.normal(.3, .4, n) + (g == "乙") * .5
    d["t3"] = base + rng.normal(.5, .9, n) + (g == "丙") * .2
    for i in range(1, 7):
        d[f"q{i}"] = np.clip(np.round(base + rng.normal(0, .7, n)), 1, 5)
    d["pass"] = np.where(rng.random(n) < 1 / (1 + np.exp(-2 * (base - 3))), "有", "沒有")
    return d


TIMES = ["t1", "t2", "t3"]


def long(d, cols):
    return d.reset_index().melt(id_vars=["index", "g"], value_vars=cols, var_name="time", value_name="y")


def box_epsilon(X):
    """Box (1954) 的 GG ε 公式，只用共變數矩陣。"""
    S = np.cov(X, rowvar=False)
    k = len(S)
    r, gm = S.mean(axis=1), S.mean()
    return k ** 2 * (np.diag(S).mean() - gm) ** 2 / ((k - 1) * ((S ** 2).sum() - 2 * k * (r ** 2).sum() + k ** 2 * gm ** 2))


def test_item_analysis(d):
    cols = [f"q{i}" for i in range(1, 7)]
    r = run(d, "item_analysis", columns=cols)["stats"]
    total = d[cols].sum(axis=1)
    k = int(np.ceil(len(d) * .27))
    lo, hi = total <= total.sort_values().iloc[k - 1], total >= total.sort_values().iloc[-k]
    a, b = d.q1[hi], d.q1[lo]
    equal = st.levene(a, b, center="median").pvalue >= .05
    assert r["items"]["q1"]["cr"] == ap(st.ttest_ind(a, b, equal_var=equal).statistic)
    assert r["items"]["q1"]["item_total_r"] == ap(np.corrcoef(d.q1, total - d.q1)[0, 1])
    rest = d[cols[1:]]
    assert r["items"]["q1"]["alpha_if_deleted"] == ap(5 / 4 * (1 - rest.var().sum() / rest.sum(axis=1).var()))
    u, s_, vt = np.linalg.svd(st.zscore(d[cols].to_numpy(), ddof=1) / np.sqrt(len(d) - 1))
    assert r["items"]["q1"]["loading"] == ap(abs(vt[0, 0]) * s_[0])
    noisy = d.assign(bad=np.random.default_rng(1).integers(1, 6, len(d)))
    assert run(noisy, "item_analysis", columns=[*cols, "bad"])["stats"]["items"]["bad"]["flags"]


def test_one_sample(d):
    r = run(d, "one_sample_t", columns=["q1", "q2"], test_value=3)["stats"]["items"]["q1"]
    ref = st.ttest_1samp(d.q1, 3)
    assert (r["t"], r["p"]) == (ap(ref.statistic), ap(ref.pvalue))
    assert r["d"] == ap((d.q1.mean() - 3) / d.q1.std())
    assert (r["ci_low"] + 3, r["ci_high"] + 3) == ap(tuple(ref.confidence_interval()))


def test_rm_anova_and_friedman(d):
    r = run(d, "rm_anova", columns=TIMES)["stats"]
    ref = AnovaRM(long(d, TIMES), "y", "index", within=["time"]).fit().anova_table.iloc[0]
    assert r["p_uncorrected"] == ap(ref["Pr > F"]) and r["F"] == ap(ref["F Value"])
    eps = box_epsilon(d[TIMES].to_numpy())
    assert r["epsilon_gg"] == ap(eps)
    assert r["mauchly_p"] < .05 and r["correction"] != "假設球形" and r["df1"] < 2
    n = len(d)
    assert r["epsilon_hf"] == ap(min(1, (n * 2 * eps - 2) / (2 * (n - 1 - 2 * eps))))
    raw = [st.ttest_rel(d[a], d[b]).pvalue for a, b in (("t1", "t2"), ("t1", "t3"), ("t2", "t3"))]
    assert [x["p"] for x in r["posthoc"]] == ap([min(1, p * 3) for p in raw])
    f = run(d, "friedman", columns=TIMES)["stats"]
    chi = st.friedmanchisquare(d.t1, d.t2, d.t3).statistic
    assert f["chi2"] == ap(chi) and f["w"] == ap(chi / (len(d) * 2))


@pytest.mark.parametrize("seed", [0, 1])
def test_two_way(d, seed):
    e = d.copy()
    e["y"] = e.t2 + seed * ((e.g == "丙") & (e.h == "女")) * 2
    r = run(e, "two_way_anova", dv="y", factor_a="g", factor_b="h")["stats"]
    ref = anova_lm(smf.ols("y ~ C(g, Sum) * C(h, Sum)", e).fit(), typ=3)
    for key, row in (("a", "C(g, Sum)"), ("b", "C(h, Sum)"), ("interaction", "C(g, Sum):C(h, Sum)")):
        assert r[key]["F"] == ap(ref.loc[row, "F"]) and r[key]["ss"] == ap(ref.loc[row, "sum_sq"])
    if seed:
        assert r["interaction"]["p"] < .05
        x = next(s for s in r["simple_effects"] if s["at"] == "h=女" and s["effect"] == "g")
        sub = e[e.h == "女"]
        ss = sum(len(v) * (v.mean() - sub.y.mean()) ** 2 for _, v in sub.groupby("g").y)
        assert x["F"] == ap(ss / 2 / ref.loc["Residual", "sum_sq"] * ref.loc["Residual", "df"])


def test_two_way_empty_cell(d):
    e = d[~((d.g == "甲") & (d.h == "男"))]
    with pytest.raises(engine.AnalysisError, match="每一格"):
        engine.run(e, "two_way_anova", {"dv": "t1", "factor_a": "g", "factor_b": "h"})


def test_mixed_two_by_two_equals_difference_t(d):
    e = d[d.g != "丙"]
    r = run(e, "mixed_anova", group="g", columns=["t1", "t2"])["stats"]
    diff = e.t2 - e.t1
    t = st.ttest_ind(diff[e.g == "甲"], diff[e.g == "乙"]).statistic
    assert r["interaction"]["F"] == ap(t ** 2)
    total = e.t1 + e.t2
    assert r["group"]["F"] == ap(st.ttest_ind(total[e.g == "甲"], total[e.g == "乙"]).statistic ** 2)
    # 型 III 時間效果：兩組差異分數的未加權平均
    a, b = diff[e.g == "甲"], diff[e.g == "乙"]
    sp = ((len(a) - 1) * a.var() + (len(b) - 1) * b.var()) / (len(e) - 2)
    assert r["time"]["F"] == ap((a.mean() + b.mean()) ** 2 / (sp * (1 / len(a) + 1 / len(b))))
    assert r["interaction"]["p"] < .05 and r["simple_effects"]


def test_mixed_matches_statsmodels_when_balanced(d):
    e = d.groupby("g").head(25)
    r = run(e, "mixed_anova", group="g", columns=TIMES)["stats"]
    z = long(e, TIMES)
    cell = z.groupby(["g", "time"]).y.mean()
    gm, gg, tt = z.y.mean(), z.groupby("g").y.mean(), z.groupby("time").y.mean()
    resid = z.y - z.groupby(["g", "time"]).y.transform("mean") - z.groupby("index").y.transform("mean") + z.groupby("g").y.transform("mean")
    sse = (resid ** 2).sum()
    ss_i = 25 * sum((cell[a, b] - gg[a] - tt[b] + gm) ** 2 for a in gg.index for b in tt.index)
    assert r["interaction"]["F"] == ap((ss_i / 4) / (sse / (72 * 2)))
    ss_t = 75 * ((tt - gm) ** 2).sum()
    assert r["time"]["F"] == ap((ss_t / 2) / (sse / (72 * 2)))
    pooled = sum(np.cov(x[TIMES], rowvar=False) for _, x in e.groupby("g")) / 3
    C = np.linalg.qr(np.column_stack([np.ones(3), np.eye(3)[:, :2]]))[0][:, 1:]
    S = C.T @ pooled @ C
    assert r["epsilon_gg"] == ap(np.trace(S) ** 2 / (2 * np.trace(S @ S)))


def test_group_differences(d):
    r = run(d, "group_differences", dvs=["t1", "t2"], factors=["h", "g"])["stats"]["rows"]
    assert len(r) == 4
    by = {(x["factor"], x["dv"]): x for x in r}
    two = by["h", "t1"]
    ref = st.ttest_ind(d.t1[d.h == two_first(d)], d.t1[d.h != two_first(d)], equal_var=not two["welch"])
    assert abs(two["stat"]) == ap(abs(ref.statistic)) and two["p"] == ap(ref.pvalue)
    three = by["g", "t2"]
    groups = [x.to_numpy() for _, x in d.groupby("g").t2]
    if not three["welch"]:
        assert three["stat"] == ap(st.f_oneway(*groups).statistic)
    ps = np.array([x["p"] for x in r])
    order = np.argsort(ps)
    holm = np.minimum(1, np.maximum.accumulate(ps[order] * np.arange(4, 0, -1)))
    assert [r[i]["p_holm"] for i in order] == ap(list(holm))


def two_first(d):
    return sorted(d.h.unique())[0]


def test_scheffe_by_hand():
    e = pd.DataFrame({"g": list("aaabbbccc"), "y": [1, 2, 3, 2, 3, 4, 7, 8, 9.]})
    r = run(e, "group_differences", dvs=["y"], factors=["g"])["stats"]["rows"][0]
    # MSw = 1；a−c 的 F_s = 36/(2/3*2) = 27；a−b 為 0.75（不顯著）
    assert r["stat"] == ap(31) and r["posthoc"] == ["a<c", "b<c"]


def test_manova(d):
    r = run(d, "manova", dvs=TIMES, group="g")["stats"]
    ref = MANOVA.from_formula("t1 + t2 + t3 ~ C(g)", d).mv_test().results["C(g)"]["stat"]
    for key, row in (("wilks", "Wilks' lambda"), ("pillai", "Pillai's trace")):
        assert r[key]["value"] == ap(ref.loc[row, "Value"])
        assert r[key]["F"] == ap(ref.loc[row, "F Value"]) and r[key]["p"] == ap(ref.loc[row, "Pr > F"])
    assert r["univariate"][0]["F"] == ap(st.f_oneway(*[x.to_numpy() for _, x in d.groupby("g").t1]).statistic)
    S = [np.cov(x[TIMES], rowvar=False) for _, x in d.groupby("g")]
    n = d.groupby("g").size().to_numpy()
    Sp = sum((k - 1) * s for k, s in zip(n, S)) / (len(d) - 3)
    M = (len(d) - 3) * np.log(np.linalg.det(Sp)) - sum((k - 1) * np.log(np.linalg.det(s)) for k, s in zip(n, S))
    assert r["box_m"] == ap(M)


def test_logistic(d):
    r = run(d, "logistic", dv="pass", predictors=["t1", "h"])["stats"]
    assert r["event"] == "有"
    X = sm.add_constant(pd.DataFrame({"t1": d.t1, "h": (d.h == sorted(d.h.unique())[1]).astype(float)}))
    ref = sm.Logit((d["pass"] == "有").astype(float), X).fit(disp=0)
    assert r["coefficients"]["t1"]["b"] == ap(ref.params["t1"]) and r["coefficients"]["t1"]["se"] == ap(ref.bse["t1"])
    assert r["coefficients"]["t1"]["or"] == ap(np.exp(ref.params["t1"]))
    assert r["chi2"] == ap(ref.llr) and r["p"] == ap(ref.llr_pvalue)
    n = len(d)
    assert r["nagelkerke"] == ap((1 - np.exp((ref.llnull - ref.llf) * 2 / n)) / (1 - np.exp(2 * ref.llnull / n)))
    assert r["accuracy"] == ap(((ref.predict(X) >= .5) == (d["pass"] == "有")).mean())


def test_logistic_errors(d):
    with pytest.raises(engine.AnalysisError, match="完全分離"):
        engine.run(d.assign(y=(d.t1 > 3).astype(int)), "logistic", {"dv": "y", "predictors": ["t1"]})
    with pytest.raises(engine.AnalysisError, match="剛好兩類"):
        engine.run(d, "logistic", {"dv": "g", "predictors": ["t1"]})


def test_partial_correlation(d):
    r = run(d, "partial_correlation", columns=["t1", "t2"], controls=["q1"])["stats"]["pairs"][0]
    R = d[["t1", "t2", "q1"]].corr().to_numpy()
    want = (R[0, 1] - R[0, 2] * R[1, 2]) / np.sqrt((1 - R[0, 2] ** 2) * (1 - R[1, 2] ** 2))
    assert r["r"] == ap(want) and r["df"] == len(d) - 3
    assert r["p"] == ap(2 * st.t.sf(abs(want) * np.sqrt(r["df"] / (1 - want ** 2)), r["df"]))


def test_multiple_response():
    text = pd.DataFrame({"m": ["閱讀, 運動", "運動", "閱讀、運動；音樂", None]})
    s = run(text, "multiple_response", columns=["m"])["stats"]
    assert s == {"counts": {"運動": 3, "閱讀": 2, "音樂": 1}, "valid": 3, "responses": 6}
    wide = pd.DataFrame({"a": [1, 1, 0, 0], "b": [0, 1, 1, 0]})
    s = run(wide, "multiple_response", columns=["a", "b"])["stats"]
    assert s == {"counts": {"a": 2, "b": 2}, "valid": 3, "responses": 4}
    with pytest.raises(engine.AnalysisError, match="0／1"):
        engine.run(wide.assign(c=5), "multiple_response", {"columns": ["a", "c"]})


def test_goodness_of_fit():
    e = pd.DataFrame({"c": ["a"] * 30 + ["b"] * 50 + ["c"] * 20})
    assert run(e, "goodness_of_fit", column="c")["stats"]["chi2"] == ap(st.chisquare([30, 50, 20]).statistic)
    for text in ("a=1, b=2, c=1", "1:2:1"):
        s = run(e, "goodness_of_fit", column="c", expected=text)["stats"]
        assert s["chi2"] == ap(st.chisquare([30, 50, 20], [25, 50, 25]).statistic)
    with pytest.raises(engine.AnalysisError, match="缺少類別"):
        engine.run(e, "goodness_of_fit", {"column": "c", "expected": "a=1, b=1"})


def test_kappa():
    rng = np.random.default_rng(2)
    a = rng.integers(1, 5, 60)
    e = pd.DataFrame({k: np.where(rng.random(60) < .6, a, rng.integers(1, 5, 60)) for k in ("r1", "r2", "r3")})
    two = run(e, "rater_agreement", columns=["r1", "r2"])["stats"]
    assert two["main"] == ap(cohen_kappa_score(e.r1, e.r2))
    w = run(e, "rater_agreement", columns=["r1", "r2"], scale="ordinal")["stats"]
    assert w["main"] == ap(cohen_kappa_score(e.r1, e.r2, weights="quadratic"))
    three = run(e, "rater_agreement", columns=["r1", "r2", "r3"])["stats"]
    assert three["fleiss_kappa"] == ap(fleiss_kappa(aggregate_raters(e.to_numpy())[0]))
    with pytest.raises(engine.AnalysisError, match="重新編碼"):
        engine.run(e.astype(str) + "級", "rater_agreement", {"columns": ["r1", "r2"], "scale": "ordinal"})


def test_icc_shrout_fleiss():
    """Shrout & Fleiss (1979) 表 2 資料；論文值 ICC(2,1)=.29、ICC(2,4)=.62；CI 為 R psych::ICC 的值。"""
    e = pd.DataFrame([[9, 2, 5, 8], [6, 1, 3, 2], [8, 4, 6, 8], [7, 1, 2, 6], [10, 5, 6, 9], [6, 2, 4, 7]],
                     columns=list("abcd"))
    s = run(e, "rater_agreement", columns=list("abcd"), scale="interval")["stats"]
    assert (round(s["icc_single"], 2), round(s["icc_average"], 2)) == (.29, .62)
    assert (s["single_low"], s["single_high"]) == ap((.019, .761), abs=.002)
    assert (s["average_low"], s["average_high"]) == ap((.071, .927), abs=.002)


def test_common_method(d):
    cols = [f"q{i}" for i in range(1, 7)]
    s = run(d, "common_method", columns=cols)["stats"]
    assert s["first"] == ap(np.linalg.eigvalsh(d[cols].corr())[-1] / 6)


def test_data_check():
    e = pd.DataFrame({"id": range(12), **{f"q{i}": [1, 2, 3, 4, 5, 2, 3, 4, 1, 2, 3, 4] for i in range(1, 4)}})
    e["q2"] = [2, 3, 4, 5, 1, 2, 4, 5, 2, 3, 4, 5]
    e["q3"] = [3.0, 4, 5, 1, 2, 2, 5, 1, 3, np.nan, 5, 9]
    e.loc[11, ["q1", "q2"]] = [4, 5]
    r = run(e, "data_check", columns=["q1", "q2", "q3"], min=1, max=5)["stats"]["rows"]
    assert r["漏答"] == [10] and r["超出範圍"] == [12] and r["整份勾同一個答案"] == [6]
    assert r["重複列"] == [int(i) + 1 for i in e.index[e[["q1", "q2", "q3"]].duplicated()]]  # 流水號不算在比對內
    base = e.assign(q1=range(12), q2=[v * 7 % 5 for v in range(12)], q3=1)
    twice = pd.concat([base, base.iloc[[0]].assign(id=99)], ignore_index=True)
    assert run(twice, "data_check")["stats"]["rows"]["重複列"] == [13]


@pytest.mark.parametrize("kind,params,msg", [
    ("rm_anova", {"columns": ["t1", "t2"]}, "至少選 3"),
    ("one_sample_t", {"columns": ["t1"]}, "檢定值"),
    ("mixed_anova", {"group": "g", "columns": ["t1"]}, "至少選 2"),
    ("manova", {"dvs": ["t1"], "group": "g"}, "至少 2"),
    ("item_analysis", {"columns": ["q1", "q2", "q3"], "cut": 60}, "比例"),
    ("partial_correlation", {"columns": ["t1", "t2"], "controls": ["t1"]}, "不可同時"),
])
def test_errors(d, kind, params, msg):
    with pytest.raises(engine.AnalysisError, match=msg):
        engine.run(d, kind, params)


def test_recode_and_standardize():
    e = pd.DataFrame({"s": [1.0, 3, 4, 5, np.nan], "g": ["七年級", "八年級", "九年級", "九年級", "七年級"]})
    a = data.apply_transform(e, {"type": "recode", "column": "s", "name": "n", "rules": "1-3=低; 4-5=高"})
    assert a.n.tolist()[:4] == ["低", "低", "高", "高"] and pd.isna(a.n[4])
    b = data.apply_transform(e, {"type": "recode", "column": "g", "name": "n", "rules": "七年級,八年級=1；其他=2"})
    assert b.n.tolist() == [1, 1, 2, 2, 1]
    c = data.apply_transform(e, {"type": "recode", "column": "g", "name": "n", "rules": "七年級=低; 其他=缺失"})
    assert c.n.isna().sum() == 3
    with pytest.raises(engine.AnalysisError, match="沒有對應"):
        data.apply_transform(e, {"type": "recode", "column": "s", "name": "n", "rules": "1-3=低"})
    z = data.apply_transform(e, {"type": "standardize", "column": "s", "name": "z"}).z
    assert z.mean() == ap(0, abs=1e-12) and z.std() == ap(1)


def test_exclude_keeps_original_row_numbers():
    e = pd.DataFrame({"s": [1.0, 9, 3, np.nan, 5], "g": list("abcab")})
    step = lambda **kw: data.apply_transform(e, {"type": "exclude", **kw})
    assert step(column="s", op="gt", value="5").index.tolist() == [0, 2, 3, 4]
    assert step(column="s", op="missing").index.tolist() == [0, 1, 2, 4]
    assert step(column="g", op="eq", value="a、c").index.tolist() == [1, 4]
    after = data.replay(e, [{"type": "exclude", "column": "__row__", "op": "eq", "value": "2"},
                            {"type": "exclude", "column": "__row__", "op": "eq", "value": "3"}])
    assert after.index.tolist() == [0, 3, 4] and len(e) == 5
    with pytest.raises(engine.AnalysisError, match="都排除"):
        step(column="g", op="ne", value="zzz")
    with pytest.raises(engine.AnalysisError, match="數值欄"):
        step(column="g", op="gt", value="1")


def test_plain_never_claims_sameness(d):
    res = engine.run(d, "mixed_anova", {"group": "h", "columns": ["q1", "q2"]})
    p = plain.explain("mixed_anova", {"group": "h", "columns": ["q1", "q2"]}, res)
    if res["stats"]["interaction"]["p"] >= .05:
        assert p["answer"].startswith("看不出") and plain.NOT_SIG in p["points"]
