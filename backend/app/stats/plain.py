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


FN = {"paired_t": _paired, "wilcoxon": _paired, "independent_t": _two, "mannwhitney": _two, "anova": _many, "kruskal": _many,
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
    if fails and kind not in ("assumptions", "reliability", "efa", "cfa", "sem", "ancova"):
        points = [*points, f"「{'、'.join(fails)}」沒有通過檢查，下結論前先看下方「前提檢查」的建議。"]
    return {"answer": answer, "points": points, "next": nxt}
