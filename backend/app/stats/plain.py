"""把統計結果翻成白話。只依據已算出的數字套固定句型，不經過 AI；讀取時才產生，舊結果也適用。"""
from __future__ import annotations

from .base import f2, finite, nz

NOT_SIG = "沒有明顯差別不等於「證明一樣」，也可能只是人數太少，看不出來。"
CAUSE = "這只代表兩者一起變動，不能說是誰造成誰。"


def _size(v, cuts, words=("很小", "小", "中等", "大")) -> str:
    return words[sum(abs(v) >= c for c in cuts)]


D, R, ETA = (.2, .5, .8), (.1, .3, .5), (.01, .06, .14)


def _p(p) -> str:
    if not finite(p):
        return "這次算不出 p 值，請看下方表格與檢查。"
    if p < .001:
        return "p 小於 .001：如果其實沒有差別或關聯，很難碰巧看到這樣的結果，所以稱為「達顯著」。"
    return (f"p = {nz(p, 3)}，小於 .05：如果其實沒有差別或關聯，不太容易碰巧看到這樣的結果，所以稱為「達顯著」。" if p < .05
            else f"p = {nz(p, 3)}，沒有小於 .05：這樣的結果有可能只是碰巧，所以稱為「未達顯著」。")


def _pairs_text(posthoc, key) -> str:
    return "；".join(f"「{x['a']}」比「{x['b']}」{'高' if x[key] > 0 else '低'}" for x in posthoc if x["p"] < .05)


def _paired(p, s, r):
    pre, post = p["pre"], p["post"]
    diff = s["mean_diff"] if "mean_diff" in s else s["z"]
    ok = s["p"] < .05
    es = ("dz", _size(s["dz"], D)) if "dz" in s else ("r", _size(s["r"], R))
    return (f"有變。「{post}」整體比「{pre}」{'高' if diff > 0 else '低'}。" if ok else f"看不出「{pre}」和「{post}」有明顯不同。",
            [_p(s["p"]), f"變化的幅度：{es[1]}（{es[0]} = {f2(s[es[0]])}）。"] + ([] if ok else [NOT_SIG]),
            "只有一組人的前後測，變化也可能來自時間或練習；有對照組的話，改選「一班用新方法、一班照舊」。")


def _two(p, s, r):
    (a, b), dv, ok = r["figures"][0]["data"][:2], p["dv"], s["p"] < .05
    hi, lo = (a, b) if (s["mean_diff"] if "mean_diff" in s else s["z"]) > 0 else (b, a)
    es = ("d", _size(s["d"], D)) if "d" in s else ("r", _size(s["r"], R))
    return (f"有差。「{hi['name']}」的{dv}比「{lo['name']}」高。" if ok else f"看不出「{a['name']}」和「{b['name']}」的{dv}有明顯差別。",
            [f"平均：「{a['name']}」{f2(a['mean'])}，「{b['name']}」{f2(b['mean'])}。", _p(s["p"]),
             f"差距的大小：{es[1]}（{es[0]} = {f2(s[es[0]])}）。"] + ([] if ok else [NOT_SIG]), "")


def _many(p, s, r):
    pv = s.get("welch_p", s["p"])
    ok, pairs = pv < .05, _pairs_text(s.get("posthoc", []), "mean_diff" if "F" in s else "z")
    es = f"η² = {nz(s['eta2'])}，屬於{_size(s['eta2'], ETA)}" if "eta2" in s else f"ε² = {nz(s['epsilon2'])}"
    pts = ["平均：" + "，".join(f"「{x['name']}」{f2(x['mean'])}" for x in r["figures"][0]["data"][:8]) + "。", _p(pv)]
    if ok:
        pts.append(f"兩兩比較：{pairs}。" if pairs else "兩兩比較時，沒有哪兩組的差別大到可以確定。")
    return (f"有差。不同「{p['group']}」的{p['dv']}不完全一樣。" if ok else f"看不出不同「{p['group']}」的{p['dv']}有明顯差別。",
            pts + [f"差距的大小：{es}。"] + ([] if ok else [NOT_SIG]), "")


def _ancova(p, s, r):
    adj, ok = sorted(s["adjusted_means"], key=lambda x: -x["mean"]), s["p"] < .05
    pts = [f"先把「{p['covariate']}」的起跑點差異扣掉，再比「{p['dv']}」。",
           "扣掉後的平均：" + "，".join(f"「{x['group']}」{f2(x['mean'])}" for x in adj[:8]) + "。", _p(s["p"]),
           f"差距的大小：{_size(s['partial_eta2'], ETA)}（淨 η² = {nz(s['partial_eta2'])}）。"]
    if s["slope_p"] < .05:
        return ("先不要下結論：這份資料不符合這個方法的前提。",
                [f"起跑點不同的人，組別之間的差距也不同（p {'< .001' if s['slope_p'] < .001 else '= ' + nz(s['slope_p'], 3)}），一個平均差無法代表所有人。"] + pts[:2],
                "請把這個結果拿給指導教授討論，常見做法是改談「對哪些起點的學生比較有效」。")
    if len(adj) > 2 and ok:
        pairs = _pairs_text(s["posthoc"], "mean_diff")
        pts.append(f"兩兩比較：{pairs}。" if pairs else "兩兩比較時，沒有哪兩組的差別大到可以確定。")
        return f"起跑點拉平後，各組的{p['dv']}仍然有差。", pts, ""
    return (f"有差。起跑點拉平後，「{adj[0]['group']}」的{p['dv']}比「{adj[-1]['group']}」高。" if ok
            else f"起跑點拉平後，看不出各組的{p['dv']}有明顯差別。",
            pts + ([] if ok else [NOT_SIG]), "如果是以原班級分組、不是隨機分配，論文裡要寫明，結論也要保守一點。" if ok else "")


def _chi(p, s, r):
    ok = s["p"] < .05
    pts = [_p(s["p"]), f"關聯強度 V = {nz(s['cramers_v'])}，越接近 1 越強。"]
    if finite(s.get("fisher_p")) and s.get("min_expected", 9) < 5:
        pts.append(f"有些格子人數太少，請以 Fisher 檢定為準（p {'< .001' if s['fisher_p'] < .001 else '= ' + nz(s['fisher_p'], 3)}）。")
        ok = s["fisher_p"] < .05
    return (f"「{p['row']}」和「{p['col']}」{'有關聯' if ok else '看不出有關聯'}。", pts, "想知道哪一格特別多或特別少，看下方交叉表的百分比。" if ok else "")


def _corr(p, s, r):
    pairs = s["pairs"]
    if len(pairs) == 1:
        x = pairs[0]
        if x["p"] >= .05:
            return f"看不出「{x['a']}」和「{x['b']}」有關聯。", [_p(x["p"]), NOT_SIG], ""
        return (f"有關聯。「{x['a']}」越高的人，「{x['b']}」通常也越{'高' if x['r'] > 0 else '低'}。",
                [_p(x["p"]), f"關聯的強度：{_size(x['r'], R)}（{nz(x['r'])}，越接近 1 或 −1 越強）。", CAUSE], "")
    sig = sorted((x for x in pairs if x["p"] < .05), key=lambda x: -abs(x["r"]))
    return (f"兩兩配成 {len(pairs)} 對，其中 {len(sig)} 對有明顯關聯。",
            [f"「{x['a']}」越高，「{x['b']}」通常越{'高' if x['r'] > 0 else '低'}（{nz(x['r'])}，{_size(x['r'], R)}）。" for x in sig[:5]]
            + ([f"其餘 {len(sig) - 5} 對見下表，有星號的就是。"] if len(sig) > 5 else []) + [CAUSE], "")


def _reg(p, s, r):
    co = s["coefficients"] if "coefficients" in s else s["steps"][-1]["coefficients"]
    names = [k for k in (p.get("predictors") or [c for cols in p.get("blocks", {}).values() for c in cols]) if k in co]
    sig = sorted((k for k in names if co[k]["p"] < .05), key=lambda k: -abs(co[k]["beta"]))
    no = [k for k in names if k not in sig]
    pts = [f"這些因素合起來，可以解釋「{p['dv']}」高低差異的 {f2(s['r2'] * 100, 0)}%。"]
    pts += [f"「{k}」越高，「{p['dv']}」通常越{'高' if co[k]['beta'] > 0 else '低'}（β = {nz(co[k]['beta'])}）。" for k in sig[:6]]
    if no:
        pts.append("同時考慮其他因素後，看不出作用的有：" + "、".join(no[:8]) + "。")
    return (f"能預測「{p['dv']}」的是：{'、'.join(f'「{k}」' for k in sig[:6])}。" if sig else f"這些因素都看不出能預測「{p['dv']}」。",
            pts + ["「預測」是統計用語，不代表它造成了結果。"], "")


def _med(p, s, r):
    x, m, y, ok = p["x"], p["m"], p["y"], s["significant"]
    return (f"{'支持' if ok else '看不出'}「{x}」透過「{m}」和「{y}」產生關聯。",
            [f"透過「{m}」的這條路，估計值是 {f2(s['indirect'])}，合理範圍 {f2(s['ci_low'])} 到 {f2(s['ci_high'])}。",
             "這個範圍沒有包含 0，所以算有這條路。" if ok else "這個範圍包含 0，表示這條路可能不存在。"],
            "同一時間填的問卷只能說「符合這個說法」，不能證明先後與因果。")


def _mod(p, s, r):
    x, w, y, ok = p["x"], p["w"], p["y"], s["interaction_p"] < .05
    return (f"會。「{x}」和「{y}」的關係，會隨「{w}」高低而不同。" if ok else f"看不出「{x}」和「{y}」的關係會因「{w}」而不同。",
            [_p(s["interaction_p"])] + ([f"{q['level']}時：{x}每多 1 分，{y}{'多' if q['slope'] > 0 else '少'} {f2(abs(q['slope']))} 分"
                                        f"（{'明顯' if q['p'] < .05 else '不明顯'}）。" for q in s["simple_slopes"]] if ok else [NOT_SIG]),
            "看下方簡單斜率圖：兩條線越不平行，代表差得越多。" if ok else "")


def _ml(p, s, r):
    icc = s["icc"]
    return (f"「{p['dv']}」的高低差異中，約 {f2(icc * 100, 0)}% 來自不同的「{p['cluster']}」。",
            [("這個比例不能忽略，用這個方法是合適的。" if icc >= .05 else "比例很低，不同群組之間差不多，用一般迴歸通常也可以。")], "")


def _alpha(p, s, r):
    a = s["alpha"]
    good = "很可靠" if a >= .8 else "可以接受" if a >= .7 else "偏低，要小心" if a >= .6 else "不夠可靠"
    return (f"這份量表{good}（α = {nz(a)}）。", ["α 看的是同一份量表的題目，大家是不是答得一致；一般希望在 .70 以上。"],
            "" if a >= .7 else "先檢查有沒有反向題還沒轉換，再看下表「刪題後 α」哪一題拖累最多。")


def _efa(p, s, r):
    return (f"這些題目大致可以分成 {s['n_factors']} 類。",
            [f"KMO = {nz(s['kmo'])}，{'適合' if s['kmo'] >= .7 else '勉強可以' if s['kmo'] >= .5 else '不適合'}做這個分析。",
             "下表數字（因素負荷量）越大，代表那一題越屬於那一類；一般看 .40 以上。"], "每一類要叫什麼名字，由你看題目內容決定。")


def _cfa(p, s, r):
    if not s["df"] > 0:
        return "題數太少，無法判斷題目分類合不合適。", ["每一類至少要有足夠的題目才能評估。"], ""
    good = all(finite(s[k]) for k in ("cfi", "rmsea", "srmr")) and s["cfi"] >= .9 and s["rmsea"] <= .08 and s["srmr"] <= .08
    return ("題目的分類和你原本設計的大致相符。" if good else "題目的分類和你原本設計的不太相符。",
            [f"CFI = {nz(s['cfi'], 3)}（希望 .90 以上）", f"RMSEA = {nz(s['rmsea'], 3)}（希望 .08 以下）", f"SRMR = {nz(s['srmr'], 3)}（希望 .08 以下）"],
            "" if good else "先看下表負荷量偏低的題目，和指導教授討論要不要刪。")


def _sem(p, s, r):
    good = s["df"] > 0 and all(finite(s[k]) for k in ("cfi", "rmsea", "srmr")) and s["cfi"] >= .9 and s["rmsea"] <= .08 and s["srmr"] <= .08
    odd = any(c["name"] == "不合理估計值" for c in r["checks"])
    inds = [e for e in s["effects"] if e["indirect"] is not None]
    pts = [f"「{q['from']}」{'越高，' if q['p'] < .05 else '對'}「{q['to']}」{'通常越' + ('高' if q['beta'] > 0 else '低') if q['p'] < .05 else '看不出作用'}（β = {nz(q['beta'])}）。" for q in s["paths"][:8]]
    pts += [f"「{e['from']}」{'可能會' if e['significant'] else '看不出會'}透過「{'、'.join(e['via'])}」影響「{e['to']}」。" for e in inds[:4]]
    pts += [f"這張圖可以解釋「{n}」高低差異的 {f2(v * 100, 0)}%。" for n, v in s["r2"].items() if 0 <= v <= 1]
    fit = f"CFI = {nz(s['cfi'], 3)}（希望 .90 以上）、RMSEA = {nz(s['rmsea'], 3)}（希望 .08 以下）、SRMR = {nz(s['srmr'], 3)}（希望 .08 以下）。"
    if odd:
        return "先不要用這個結果：算出了不合理的數字。", ["通常是人數太少、某一組分數彼此太像，或分組放錯了。"], "檢查每一組放的分數，再重跑一次。"
    if not good:
        return ("你畫的關係圖和資料不太相符，下面的關係先不要當成結論。", [fit, *pts], "先看「測量模式」哪些分數的數字低於 .50，再和指導教授討論怎麼調整。")
    return "你畫的關係圖和資料大致相符。", [fit, *pts], "「影響」是依你的理論設定的方向；同一時間填的問卷不能證明因果。"


def _cluster(p, s, r):
    def look(x):
        hi, lo = [c for c, z in x["z"].items() if z > .5], [c for c, z in x["z"].items() if z < -.5]
        return "，".join(filter(None, [f"{'、'.join(hi)}偏高" if hi else "", f"{'、'.join(lo)}偏低" if lo else ""])) or "各項都接近平均"

    who = lambda x: f"（{'、'.join(x['members'][:12])}{'等' if len(x['members']) > 12 else ''}）" if s["unit"] else ""
    q = s["silhouette"]
    return (f"大致可以分成 {s['k']} 種類型。" if q >= .25 else f"勉強分成 {s['k']} 種，但看不出明顯的類型。",
            [f"第 {x['cluster']} 群，{x['n']} {'個' if s['unit'] else '人'}{who(x)}：{look(x)}。" for x in s["clusters"]]
            + [f"分得{'很清楚' if q >= .5 else '還可以' if q >= .25 else '不清楚'}（輪廓係數 {nz(q)}，越接近 1 越清楚）。"],
            "電腦一定會分出群來，不代表真的有這幾種類型。請看每一群的特徵，自己取名字，並說明是否符合理論。")


def _desc(p, s, r):
    rows = [(k, v) for k, v in s.items() if isinstance(v, dict) and finite(v.get("mean"))]
    return ("這是大家分數的整體樣子，還沒有比較或檢定。",
            [f"「{k.replace('|', '｜')}」平均 {f2(v['mean'])}，分散程度（標準差）{f2(v['sd'])}。" for k, v in rows[:6]]
            + ["標準差越大，代表大家的答案差得越多。"], "")


def _freq(p, s, r):
    pts = []
    for c, v in list(s.items())[:6]:
        if isinstance(v, dict) and v and sum(v.values()):
            k = max(v, key=v.get)
            pts.append(f"「{c}」以「{k}」最多，{v[k]} 人（{f2(v[k] / sum(v.values()) * 100, 0)}%）。")
    return "這是填答者的組成，通常放在第四章第一節。", pts, ""


def _power(p, s, r):
    if s["mode"] == "apriori":
        per = f"每組 {s['n']} 人，總共 {s['total_n']} 人" if s["test"] == "ttest_ind" else f"{s['total_n']} 人"
        return f"至少需要{per}。", ["這是填答有效的人數，發放時建議多抓一些，避免有人漏答。"], ""
    return (f"以現在的人數，真的有差別時，大約有 {f2(s['power'] * 100, 0)}% 的機會看得出來。", ["一般希望在 80% 以上。"], "")


def _assume(p, s, r):
    bad = [c for c in r["checks"] if c["status"] != "pass"]
    return ("資料大致符合常用方法的前提。" if not bad else f"有 {len(bad)} 項要留意，但不一定不能用。",
            [f"{c['name']}：{c['suggestion'] or c['detail']}" for c in bad[:5]], "")


def _item(p, s, r):
    bad = [(k, v) for k, v in s["items"].items() if v["flags"]]
    return (f"有 {len(bad)} 題建議再看一下。" if bad else "每一題都通過常用的篩選標準。",
            [f"「{k}」：{'、'.join(v['flags'])}。" for k, v in bad[:8]]
            + ["決斷值看的是「高分的人和低分的人，這題答得有沒有差」，越大越能分辨。"],
            "要不要刪由你決定：先看題意，和指導教授討論；刪掉後記得重跑一次。" if bad else "")


def _one(p, s, r):
    mu, pts, high = s["test_value"], [], []
    for k, v in list(s["items"].items())[:6]:
        word = f"明顯{'高' if v['mean_diff'] > 0 else '低'}於 {mu:g}" if v["p"] < .05 else f"看不出和 {mu:g} 有明顯不同"
        pts.append(f"「{k}」平均 {f2(v['mean'])}，{word}（差距{_size(v['d'], D)}）。")
    if any(v["p"] >= .05 for v in s["items"].values()):
        pts.append(NOT_SIG)
    n_sig = sum(v["p"] < .05 for v in s["items"].values())
    return f"{len(s['items'])} 個分數中，有 {n_sig} 個和 {mu:g} 有明顯差距。", pts, ""


def _rm(p, s, r):
    ok = s["p"] < .05
    pts = ["平均：" + "，".join(f"「{k}」{f2(v)}" for k, v in list(s["means"].items())[:8]) + "。", _p(s["p"])]
    if ok:
        pairs = _pairs_text(s["posthoc"], "mean_diff")
        pts.append(f"兩兩比較：{pairs}。" if pairs else "兩兩比較時，沒有哪兩次的差別大到可以確定。")
    pts.append(f"差距的大小：{_size(s['partial_eta2'], ETA)}（淨 η² = {nz(s['partial_eta2'])}）。")
    return ("有變。這幾次測量不完全一樣。" if ok else "看不出這幾次測量有明顯變化。", pts + ([] if ok else [NOT_SIG]),
            "只有一組人時，變化也可能來自時間或練習。")


def _friedman(p, s, r):
    ok = s["p"] < .05
    pairs = _pairs_text(s["posthoc"], "direction")
    return ("有變。這幾次測量不完全一樣。" if ok else "看不出這幾次測量有明顯變化。",
            [_p(s["p"])] + ([f"兩兩比較：{pairs}。" if pairs else "兩兩比較時，沒有哪兩次的差別大到可以確定。"] if ok else [NOT_SIG]), "")


def _simple(s):
    sig = [x for x in s["simple_effects"] if x["p_adj"] < .05]
    return [f"在「{x['at']}」時，「{x['effect']}」之間有明顯差別。" for x in sig[:6]] or ["分開看每一種情況時，沒有哪一處的差別大到可以確定。"]


def _twoway(p, s, r):
    a, b, ok = p["factor_a"], p["factor_b"], s["interaction"]["p"] < .05
    if ok:
        return (f"會互相影響：「{a}」造成的差別，要看「{b}」是哪一種。", [_p(s["interaction"]["p"]), *_simple(s)],
                "看下方折線圖：線越不平行，代表越互相影響。結論要分情況講，不要只講整體平均。")
    mains = [f"整體來看，不同「{n}」之間{'有' if s[k]['p'] < .05 else '看不出有'}明顯差別。" for k, n in (("a", a), ("b", b))]
    return (f"看不出「{a}」和「{b}」會互相影響。", [_p(s["interaction"]["p"]), *mains, NOT_SIG], "")


def _mixed_anova(p, s, r):
    g, ok = p["group"], s["interaction"]["p"] < .05
    if ok:
        return (f"不一樣。不同「{g}」的變化情形有明顯差別。",
                [_p(s["interaction"]["p"]), f"差距的大小：{_size(s['interaction']['partial_eta2'], ETA)}。", *_simple(s)],
                "看下方折線圖誰進步得多。如果是以原班級分組、不是隨機分配，結論要保守一點。")
    return (f"看不出不同「{g}」的變化情形有明顯差別。",
            [_p(s["interaction"]["p"]), f"不分組來看，各次之間{'有' if s['time']['p'] < .05 else '看不出有'}明顯變化。",
             f"不分時間來看，各組之間{'有' if s['group']['p'] < .05 else '看不出有'}明顯差別。", NOT_SIG], "")


def _groupdiff(p, s, r):
    sig = [x for x in s["rows"] if x["p"] < .05]
    pts = [f"不同「{x['factor']}」的{x['dv']}有差" + (f"（{'、'.join(x['posthoc'][:4])}）" if x["posthoc"] else "") + "。" for x in sig[:8]]
    if len(sig) < len(s["rows"]):
        pts.append(NOT_SIG)
    if len(s["rows"]) > 1:
        pts.append(f"一次比很多項，容易有碰巧的結果；用較嚴格的標準（Holm 校正）後，剩下 {sum(x['p_holm'] < .05 for x in s['rows'])} 項。")
    return f"比了 {len(s['rows'])} 項，其中 {len(sig)} 項有明顯差別。", pts, ""


def _manova(p, s, r):
    ok = s["p"] < .05
    bad = [x["dv"] for x in s["univariate"] if x["p"] < s["alpha_adjusted"]]
    return (f"有差。把這些分數合起來看，不同「{p['group']}」不完全一樣。" if ok else f"合起來看，看不出不同「{p['group']}」有明顯差別。",
            [_p(s["p"])] + ([f"個別來看，有明顯差別的是：{'、'.join(bad)}。" if bad else "個別來看，沒有哪一個分數的差別大到可以確定。"] if ok else [NOT_SIG]), "")


def _logit(p, s, r):
    co = [(k, v) for k, v in s["coefficients"].items() if k != "常數"]
    sig = [(k, v) for k, v in co if v["p"] < .05]
    pts = [f"「{k}」越高（或符合）時，是「{s['event']}」的勝算{'提高' if v['b'] > 0 else '降低'}（勝算比 {f2(v['or'])}）。"
           for k, v in sig[:6]]
    pts.append(f"用這個模型去猜，猜對 {f2(s['accuracy'] * 100, 0)}%；全部猜人數多的那一類，也能猜對 {f2(s['baseline'] * 100, 0)}%。")
    pts.append("勝算比不是「機率變幾倍」，也不代表它造成了結果。")
    return (f"和是不是「{s['event']}」有關的是：{'、'.join(f'「{k}」' for k, _ in sig[:6])}。" if sig
            else f"看不出這些因素能預測是不是「{s['event']}」。"), pts, ""


def _partial(p, s, r):
    ctr = "、".join(p["controls"])
    pts = [f"「{x['a']}」和「{x['b']}」：原本 {nz(x['zero_order'])}，扣掉後 {nz(x['r'])}，"
           + (f"仍有明顯關聯（{'同方向' if x['r'] > 0 else '反方向'}）。" if x["p"] < .05 else "看不出有關聯。") for x in s["pairs"][:6]]
    n_sig = sum(x["p"] < .05 for x in s["pairs"])
    return f"扣掉「{ctr}」的影響後，{len(s['pairs'])} 對中有 {n_sig} 對有明顯關聯。", pts + [CAUSE], ""


def _multi(p, s, r):
    top = sorted(s["counts"].items(), key=lambda kv: -kv[1])[:5]
    return (f"最多人勾的是「{top[0][0]}」。",
            [f"「{k}」：{v} 人勾選（{f2(v / s['valid'] * 100, 0)}% 的填答者）。" for k, v in top]
            + ["每個人可以勾好幾個，所以百分比加起來會超過 100%。"], "")


def _gof(p, s, r):
    ok = s["p"] < .05
    return (f"「{p['column']}」的人數分布和預期{'不一樣' if ok else '看不出有明顯不同'}。",
            [_p(s["p"])] + [f"「{k}」實際 {f2(v, 0)} 人，預期約 {f2(s['expected'][k], 1)} 人。" for k, v in list(s["observed"].items())[:8]]
            + ([] if ok else [NOT_SIG]), "")


def _rater(p, s, r):
    v = s["main"]
    good = "很一致" if v >= .8 else "大致一致" if v >= .6 else "普通" if v >= .4 else "不太一致"
    name = "ICC" if s["scale"] == "interval" else "κ"
    pts = [f"主要指標 {name} = {nz(v)}（越接近 1 越一致；一般希望 .60 以上）。"]
    if "percent_agreement" in s:
        pts.append(f"所有人給一樣評分的比例是 {f2(s['percent_agreement'] * 100, 0)}%；這個比例沒有扣掉碰巧猜中的部分。")
    return f"評分者之間{good}。", pts, "" if v >= .6 else "建議先討論評分標準、舉例校準後，再重新評一次。"


def _cmb(p, s, r):
    low = s["first"] < .5
    return ("沒有發現「單一因素解釋大部分」的情形。" if low else "要注意：很大一部分差異可能來自同一個來源。",
            [f"第一個因素解釋了 {f2(s['first'] * 100, 0)}%（常用判準是低於 50%）。", "這個方法很粗略，通過不代表一定沒有問題。"], "")


def _check_data(p, s, r):
    bad = [(k, v) for k, v in s["rows"].items() if v]
    return (f"有 {len(bad)} 類情況要看一下。" if bad else "沒有發現明顯的問題。",
            [f"{k}：{len(v)} 筆（第 {'、'.join(map(str, v[:10]))}{' 等' if len(v) > 10 else ''} 筆）。" for k, v in bad],
            "系統不會自動刪。確定是無效問卷的話，到「資料集」用「排除資料」處理，並在論文寫明排除幾份、為什麼。" if bad else "")


def _num(v) -> str:
    return f"{v:.4g}" if finite(v) else "算不出來"


def _curvefit(p, s, r):
    bad = any(c["status"] != "pass" and c["name"] in ("殘差規律", "斜率", "EC50 位置", "曲線可信度") for c in r["checks"])
    pts = [f"這條線大約可以解釋「{p['y']}」高低變化的 {f2(s['r2'] * 100, 1)}%（R²）。R² 高不代表曲線形狀一定對。"]
    pts += [f"{k}：約 {_num(v['estimate'])}，合理範圍 {_num(v['ci_low'])} 到 {_num(v['ci_high'])}。" for k, v in s["params"].items()]
    if finite(s["lod"]):
        pts.append(f"大約低於 {_num(s['lod'])} 就很難分辨有沒有（偵測極限）；要到 {_num(s['loq'])} 以上，量出來的數字才比較可靠（定量極限）。")
    pts.append(f"只適用在量過的範圍（{_num(s['x_min'])} 到 {_num(s['x_max'])}），超出範圍不要直接套用。")
    return ("曲線算出來了，但有地方要留意，先看下方檢查再使用。" if bad else f"曲線算出來了，可以描述「{p['x']}」和「{p['y']}」的對應關係。",
            pts, "看圖上的點有沒有沿著線走；殘差圖最好看不出規律。")


def _factorial(p, s, r):
    sig = [k for k, v in s["effects"].items() if v["p"] < .05]
    inter = [k for k in sig if s["effects"][k]["order"] > 1]
    pts = [f"「{k}」：{'有' if v['p'] < .05 else '看不出有'}明顯作用（偏 η² = {nz(v['partial_eta2'])}）。" for k, v in list(s["effects"].items())[:10]]
    if inter:
        pts.append(f"「{'、'.join(inter)}」會互相影響，單一因素的結果要分情況講。")
    if len(sig) < len(s["effects"]):
        pts.append(NOT_SIG)
    return (f"對「{p['dv']}」有明顯作用的是：{'、'.join(sig)}。" if sig else f"看不出這些因素讓「{p['dv']}」有明顯不同。",
            pts, "只有在因素是你隨機分配時，才能說是它造成的差別。")


def _roc(p, s, r):
    a = s["auc"]
    word = "方向可能選反了" if a < .5 else "幾乎分不出來" if s["ci_low"] <= .5 else "很好" if a >= .9 else "不錯" if a >= .8 else "普通" if a >= .7 else "偏弱"
    return (f"用「{p['score']}」分辨兩類的能力：{word}（AUC = {nz(a, 3)}）。",
            [f"AUC 的合理範圍是 {nz(s['ci_low'], 3)} 到 {nz(s['ci_high'], 3)}；.50 等於亂猜，1 是完全分得開。",
             f"建議分界點：{_num(s['cutoff'])}。",
             f"真正有狀況的人，約 {f2(s['sensitivity'] * 100, 0)}% 抓得出來；沒狀況的人，約 {f2(s['specificity'] * 100, 0)}% 不會被誤判。",
             "分界點是從這批資料挑的，換一批人表現通常會差一些。"],
            "不要只憑這個分數下個人診斷；先用另一批資料驗證。")


def _agreement(p, s, r):
    prop = finite(s["slope_p"]) and s["slope_p"] < .05
    return (f"「{p['method_a']}」平均比「{p['method_b']}」{'高' if s['bias'] > 0 else '低' if s['bias'] < 0 else '多'} {_num(abs(s['bias']))}。",
            [f"大約 95% 的情況下，兩者的差落在 {_num(s['loa_low'])} 到 {_num(s['loa_high'])} 之間。",
             "能不能互相取代，統計不能替你決定：要看這麼大的差距在你的專業上能不能接受。"]
            + (["差距會隨數值大小改變，上面的範圍不能一體適用。"] if prop else []),
            "先和指導教授或依文獻定好可接受的差距，再對照這個範圍。")


def _equivalence(p, s, r):
    pts = [f"平均差 {f2(s['mean_diff'])}，合理範圍（90%）{f2(s['ci_low'])} 到 {f2(s['ci_high'])}；你設的可接受範圍是 {_num(s['low'])} 到 {_num(s['high'])}。"]
    if s["equivalent"]:
        return ("可以說差距在你設的可接受範圍內。", pts + ["「相等」是指小到你認定可以忽略，不是完全一樣。"],
                "論文要寫明可接受範圍是怎麼決定的，而且是看資料前就定好。")
    return ("還不能說兩者相等。", pts + ["這也不代表兩者一定不同，可能只是人數不夠。"], "不要事後放寬範圍；可以增加人數。")


def _survival(p, s, r):
    pts = [f"「{g}」：{v['n']} 人中 {v['events']} 人發生；"
           + ("到追蹤結束時，發生的人還沒超過一半。" if v["median"] is None else f"大約一半的人在 {_num(v['median'])} 之前發生。")
           for g, v in list(s["groups"].items())[:8]]
    for g, v in list(s["hr"].items())[:6]:
        pts.append(f"同一時間點，「{g}」發生事件的風險大約是「{v['reference']}」的 {f2(v['hr'])} 倍"
                   f"（合理範圍 {f2(v['ci_low'])} 到 {f2(v['ci_high'])}）。")
    if not s["logrank"]:
        return "這是「多久之後發生」的整體情形，還沒有分組比較。", pts, ""
    ok = s["logrank"]["p"] < .05
    return ("各組發生的快慢有明顯不同。" if ok else "看不出各組發生的快慢有明顯不同。",
            pts + [_p(s["logrank"]["p"])] + ([] if ok else [NOT_SIG]), "分組如果不是隨機分配的，不能說是分組造成的差別。")


def _count(p, s, r):
    co = [(k, v) for k, v in s["coefficients"].items() if k != "常數"]
    sig = [(k, v) for k, v in co if v["p"] < .05]
    pts = [f"「{k}」越高（或符合）時，次數傾向{'較多' if v['irr'] > 1 else '較少'}（IRR = {f2(v['irr'])}，合理範圍 {f2(v['ci_low'])} 到 {f2(v['ci_high'])}）。"
           for k, v in sig[:6]]
    pts.append(f"這次採用的是{'負二項' if s['model'] == 'negbin' else 'Poisson'}模型。")
    pts.append("IRR 1.50 表示次數約多五成、0.70 約少三成；這是關聯，不代表是它造成的。")
    return (f"和「{p['dv']}」次數有關的是：{'、'.join(f'「{k}」' for k, _ in sig[:6])}。" if sig else f"看不出這些因素和「{p['dv']}」的次數有關。"), pts, ""


def _pairedprop(p, s, r):
    ok = s["p"] < .05
    pts = [f"「{k}」中是「{s['event']}」的占 {f2(v * 100, 0)}%。" for k, v in list(s["proportions"].items())[:8]] + [_p(s["p"])]
    if ok and s["method"] == "cochran":
        pairs = [f"「{x['a']}」比「{x['b']}」{'高' if x['diff'] > 0 else '低'}" for x in s["posthoc"] if x["p"] < .05]
        pts.append(f"兩兩比較：{'；'.join(pairs)}。" if pairs else "兩兩比較時，沒有哪兩欄的差別大到可以確定。")
    return (f"比例有明顯不同。" if ok else "看不出比例有明顯不同。", pts + ([] if ok else [NOT_SIG]),
            "只有一組人時，改變也可能來自時間或練習。")


def _randomize(p, s, r):
    return (f"分好了，共 {s['n']} 人。", ["，".join(f"「{k}」{v} 人" for k, v in s["counts"].items()) + "。",
            f"用同樣的人數、組名、區塊大小和種子 {s['seed']} 再跑一次，會得到同一份名單。"],
            "收案前把名單交給不負責收案的人保管，並依序號分派，不要挑人。")


def _singlecase(p, s, r):
    pts = [f"{x['from']} 到 {x['to']}：平均{'增加' if x['mean_diff'] > 0 else '減少' if x['mean_diff'] < 0 else '沒有改變'}"
           f" {f2(abs(x['mean_diff']))}；超過基線最好表現的次數占 {f2(x['pnd'], 0)}%，NAP = {nz(x['nap'])}。" for x in s["comparisons"][:6]]
    sign = 1 if s["direction"] == "increase" else -1
    good = all(sign * x["mean_diff"] > 0 and x["nap"] >= .66 for x in s["comparisons"])
    return ("介入期的表現整體朝你希望的方向改變。" if good else "看不出介入期有穩定朝希望方向改變。",
            pts + ["這些是描述，不是顯著性檢定；要搭配折線圖判讀。"],
            "只有一次「基線→介入」時，很難排除其他原因；重複撤除或跨個案重現會更有說服力。")


def _its(p, s, r):
    co = s["coefficients"]
    def say(k, up, down):
        v = co[k]
        return (f"{k}：{up if v['b'] > 0 else down} {f2(abs(v['b']))}" + ("（明顯）。" if v["p"] < .05 else "（不確定，可能只是波動）。"))
    ok = co["水準變化"]["p"] < .05 or co["斜率變化"]["p"] < .05
    return ("介入前後的走勢有明顯改變。" if ok else "看不出介入前後的走勢有明顯改變。",
            [say("水準變化", "一開始往上跳", "一開始往下掉"), say("斜率變化", "之後每期多增加", "之後每期少增加"),
             "這只說明改變發生在那個時間點前後，不能排除同時期的其他原因。"] + ([] if ok else [NOT_SIG]), "")


def _meta(p, s, r):
    null = 1 if s["log_ratio"] else 0
    crosses = s["ci_low"] <= null <= s["ci_high"]
    pts = [f"合併 {s['k']} 篇：{f2(s['pooled'])}，合理範圍 {f2(s['ci_low'])} 到 {f2(s['ci_high'])}（{null} 代表沒有效果）。",
           f"研究之間的不一致程度 I² = {f2(s['i2'] * 100, 0)}%（{'高' if s['i2'] >= .75 else '中等偏高' if s['i2'] >= .5 else '不高'}）。"]
    if finite(s["pred_low"]):
        pts.append(f"下一個類似研究的結果，可能落在 {f2(s['pred_low'])} 到 {f2(s['pred_high'])}。")
    if s["k"] < 10:
        pts.append("研究不到 10 篇，看不太出來有沒有「只有好結果才被發表」的問題。")
    return ("合併後看不出有明顯效果。" if crosses else f"合併後的結果{'大於' if s['pooled'] > null else '小於'} {null}，看得出有效果或關聯。",
            pts, "合併結果的可信度取決於納入研究的品質；搜尋與篩選過程要寫清楚。")


def _delphi(p, s, r):
    done = [k for k, v in s["items"].items() if v["verdict"] == "達成共識"]
    rest = [k for k, v in s["items"].items() if v["verdict"] != "達成共識"]
    pts = [f"達成共識：{'、'.join(done[:15])}{' 等' if len(done) > 15 else ''}。" if done else "目前沒有題目達成共識。"]
    if rest:
        pts.append(f"還沒完全達成：{'、'.join(rest[:15])}{' 等' if len(rest) > 15 else ''}。")
    if finite(s["w"]):
        pts.append(f"專家對題目高低順序的一致程度 W = {nz(s['w'])}（0 到 1，越大越一致）。")
    return (f"{s['n_items']} 題中有 {len(done)} 題達成共識。", pts,
            "判定標準是常見做法之一，請依你引用的文獻確認；未達共識的題目可修改後進下一輪。")


def _ahp(p, s, r):
    top = sorted(s["weights"].items(), key=lambda kv: -kv[1])
    ok = s["cr"] <= .10
    return (f"權重最高的是「{top[0][0]}」。" if ok else "專家的判斷前後不太一致，權重先不要直接使用。",
            [f"「{k}」占 {f2(v * 100, 1)}%。" for k, v in top[:10]] + [f"一致性比率 CR = {nz(s['cr'], 3)}（要 .10 以下）。"],
            "" if ok else "請專家重新檢視互相矛盾的比較後再算一次。")


def _sus(p, s, r):
    m, pv = s["mean"], s["p"]
    if finite(pv) and pv < .05:
        answer = f"平均 {f2(m, 1)} 分，明顯{'高' if m > 68 else '低'}於常見基準 68 分。"
    else:
        answer = f"平均 {f2(m, 1)} 分，看不出和常見基準 68 分有明顯不同。"
    return (answer, [f"分數範圍 0 到 100，但它不是百分比。合理範圍約 {f2(s['ci_low'], 1)} 到 {f2(s['ci_high'], 1)}。",
                     f"共 {s['n']} 人作答。"], "想知道卡在哪裡，需要搭配訪談或操作觀察。")


FN = {"curve_fit": _curvefit, "factorial_anova": _factorial, "roc": _roc, "method_agreement": _agreement,
      "equivalence": _equivalence, "survival": _survival, "count_regression": _count, "paired_proportion": _pairedprop,
      "randomize": _randomize, "single_case": _singlecase, "interrupted_ts": _its, "meta_analysis": _meta,
      "delphi": _delphi, "ahp": _ahp, "sus": _sus,
      "item_analysis": _item, "one_sample_t": _one, "rm_anova": _rm, "friedman": _friedman, "two_way_anova": _twoway,
      "mixed_anova": _mixed_anova, "group_differences": _groupdiff, "manova": _manova, "logistic": _logit,
      "partial_correlation": _partial, "multiple_response": _multi, "goodness_of_fit": _gof, "rater_agreement": _rater,
      "common_method": _cmb, "data_check": _check_data,
      "paired_t": _paired, "wilcoxon": _paired, "independent_t": _two, "mannwhitney": _two, "anova": _many, "kruskal": _many,
      "ancova": _ancova, "chi_square": _chi, "correlation": _corr, "regression": _reg, "hierarchical_regression": _reg,
      "mediation": _med, "moderation": _mod, "multilevel": _ml, "reliability": _alpha, "efa": _efa, "cfa": _cfa, "sem": _sem, "cluster": _cluster,
      "descriptives": _desc, "frequencies": _freq, "power": _power, "assumptions": _assume}


def explain(kind: str, params: dict, res: dict) -> dict | None:
    """回傳 {answer, points, next}；欄位不齊（例如舊版結果）時回 None，畫面就不顯示這一塊。"""
    try:
        answer, points, nxt = FN[kind](params, res["stats"], res)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    fails = [c["name"] for c in res.get("checks", []) if c["status"] == "fail"]
    if fails and kind not in ("assumptions", "reliability", "efa", "cfa", "sem", "ancova", "item_analysis", "data_check"):
        points = [*points, f"「{'、'.join(fails)}」沒有通過檢查，下結論前先看下方「前提檢查」的建議。"]
    return {"answer": answer, "points": points, "next": nxt}
