"""結構方程模式：潛在變項之間的路徑、直接／間接／總效果（semopy，最大概似法）。"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .base import AnalysisError, check, f2, finite, fp, nz, par, pt, register, result, stars, table
from .cfa import estimate, fit_checks, fit_tables, prepare

DRAWS = 20000


def _parse_paths(text: str | None, names: list[str]) -> list[tuple[int, int]]:
    """回傳 (起點, 終點)。留空時，依排列順序由前面的變項指向後面所有變項。"""
    k = len(names)
    if not (text or "").strip():
        return [(i, j) for j in range(k) for i in range(j)]
    out = []
    for part in filter(None, (s.strip() for s in re.split(r"[,，、;；\n]+", text))):
        ends = [s.strip() for s in re.split(r"->|→|＞|>", part)]
        if len(ends) < 2 or any(e not in names for e in ends):
            raise AnalysisError(f"看不懂路徑「{part}」。請寫成「{names[0]}→{names[-1]}」，名稱要和變項名稱完全相同，多條用逗號分開。")
        out += [(names.index(a), names.index(b)) for a, b in zip(ends, ends[1:])]
    return list(dict.fromkeys(out))


def _order(paths, k) -> list[int]:
    left, order = set(range(k)), []
    while left:
        free = [i for i in sorted(left) if not any(b == i and a in left for a, b in paths)]
        if not free:
            raise AnalysisError("路徑繞成一圈了（例如 A→B→A）。這個分析只支援單向的關係圖。")
        order += free
        left -= set(free)
    return order


@register("sem", "結構方程模式", "模型", "潛在變項的路徑關係、適配指標與直接／間接／總效果",
          [par("latents", "潛在變項與觀察指標", "columns_group", numeric_only=True, help="依「原因 → 中介 → 結果」排列；每個變項至少 2 個指標（通常放各構面的平均分數）。"),
           par("paths", "路徑", "text", False, help="留空時由前面的變項指向後面所有變項。自訂寫法：領導→幸福感, 幸福感→學習態度。"),
           par("seed", "亂數種子", "number", False, 42)])
def sem(df, p):
    groups = p["latents"]
    names, k = list(groups), len(groups)
    if k < 2:
        raise AnalysisError("結構方程模式至少需要 2 個潛在變項；只有 1 個時請用驗證性因素分析。")
    paths = _parse_paths(p["paths"], names)
    order = _order(paths, k)
    alone = [names[i] for i in range(k) if not any(i in e for e in paths)]
    if alone:
        raise AnalysisError(f"「{'、'.join(alone)}」沒有連到任何路徑，請補上路徑或移除這個變項。")
    data, alias, meas_desc, note = prepare(df, groups, "變項", 2)
    endo = [j for j in order if any(b == j for _, b in paths)]
    desc = meas_desc + "\n" + "\n".join(
        f"F{j} ~ " + " + ".join(f"p{a}t{j}*F{a}" for a, b in paths if b == j) for j in endo)
    fail = "模型無法收斂。常見原因是樣本太少、指標彼此太像，或反向題還沒轉換。"
    m = estimate(desc, data, fail)
    est, model = m["est"], m["model"]

    active = [n for n, q in model.parameters.items() if q.active]
    V = np.asarray(model.calc_fim(inverse=True)[1])
    labels = [f"p{a}t{b}" for a, b in paths]
    idx = [active.index(x) for x in labels]
    b_hat, cov = np.asarray(model.param_vals)[idx], V[np.ix_(idx, idx)]
    if not (np.isfinite(b_hat).all() and np.isfinite(cov).all()):
        raise AnalysisError(fail)

    lat = [f"F{i}" for i in range(k)]
    reg = est[(est["op"] == "~") & est["lval"].isin(lat) & est["rval"].isin(lat)].set_index(["rval", "lval"])
    B = np.zeros((k, k))  # B[終點, 起點]
    prow, pstats, edges = [], [], []
    for (a, b), raw in zip(paths, b_hat):
        r = reg.loc[(f"F{a}", f"F{b}")]
        beta, se = float(r["Est. Std"]), float(pd.to_numeric(r["Std. Err"], errors="coerce"))
        pv = float(pd.to_numeric(r["p-value"], errors="coerce"))
        B[b, a] = beta
        pstats.append({"from": names[a], "to": names[b], "b": raw, "se": se, "beta": beta, "p": pv})
        prow.append({"path": f"{names[a]} → {names[b]}", "b": f2(raw, 3), "se": f2(se, 3), "z": f2(raw / se), "p": fp(pv), "beta": nz(beta) + stars(pv)})
        edges.append((a, b, nz(beta) + stars(pv)))

    # 間接效果：各條路徑係數相乘後加總；信賴區間以參數共變異矩陣做蒙地卡羅模擬
    rng = np.random.default_rng(int(p["seed"]))
    w, U = np.linalg.eigh(cov)
    draws = b_hat + rng.standard_normal((DRAWS, len(idx))) @ (U * np.sqrt(np.clip(w, 0, None))).T
    sims = np.zeros((DRAWS, k, k))
    raw_B = np.zeros((k, k))
    for c, (a, b) in enumerate(paths):
        sims[:, b, a], raw_B[b, a] = draws[:, c], b_hat[c]
    eye = np.eye(k)
    total_sim = np.linalg.inv(eye - sims) - eye
    total_std, total_raw = np.linalg.inv(eye - B) - eye, np.linalg.inv(eye - raw_B) - eye
    erow, effects = [], []
    for a in order:
        for b in order:
            if a == b or not finite(total_std[b, a]) or not _reach(paths, a, b):
                continue
            has_ind = any(x == a and y != b and _reach(paths, y, b) for x, y in paths)
            ind = total_std[b, a] - B[b, a]
            e = {"from": names[a], "to": names[b], "direct": B[b, a] if (a, b) in paths else None, "indirect": ind if has_ind else None,
                 "total": total_std[b, a], "significant": None}
            ci = "—"
            if has_ind:
                s = total_sim[:, b, a] - sims[:, b, a]
                lo, hi = np.percentile(s, [2.5, 97.5])
                e.update(indirect_raw=total_raw[b, a] - raw_B[b, a], ci_low=lo, ci_high=hi, significant=bool(lo > 0 or hi < 0),
                         via=[names[y] for y in order if y not in (a, b) and _reach(paths, a, y) and _reach(paths, y, b)])
                ci = f"{f2(e['indirect_raw'], 3)} [{f2(lo, 3)}, {f2(hi, 3)}]"
            effects.append(e)
            erow.append({"path": f"{names[a]} → {names[b]}", "d": nz(B[b, a]) if (a, b) in paths else "—", "i": nz(ind) if has_ind else "—",
                         "t": nz(total_std[b, a]), "ci": ci})
    # 內生變項的解釋量＝1 − 標準化殘差變異
    resid = est[(est["op"] == "~~") & (est["lval"] == est["rval"])].set_index("lval")["Est. Std"]
    r2 = {names[j]: 1 - float(resid[f"F{j}"]) for j in endo}

    mrow, low, heywood, loadings = [], [], False, {}
    back = {v: c for c, v in alias.items()}
    for i, n in enumerate(names):
        sub = est[(est["op"] == "~") & (est["rval"] == f"F{i}") & ~est["lval"].isin(lat)]
        lam = sub["Est. Std"].astype(float).to_numpy()
        heywood = heywood or bool((np.abs(lam) > 1).any())
        cr = float(lam.sum() ** 2 / (lam.sum() ** 2 + np.clip(1 - lam ** 2, 0, None).sum()))
        loadings[n] = {back[v]: x for v, x in zip(sub["lval"], lam)}
        low += [back[v] for v, x in zip(sub["lval"], lam) if abs(x) < .5]
        for q, (v, x) in enumerate(zip(sub["lval"], lam)):
            mrow.append({"f": n if q == 0 else "", "item": back[v], "beta": nz(x), "cr": nz(cr) if q == 0 else "", "ave": nz(np.mean(lam ** 2)) if q == 0 else ""})
    checks = fit_checks(m)
    n_obs = len(data)
    if n_obs < 200:
        checks.append(check("樣本量", "warn", f"*N* = {n_obs}", "結構方程模式一般建議至少 200 人，人數較少時係數不穩定。"))
    if heywood or any(v < 0 or v > 1 for v in r2.values()):
        checks.append(check("不合理估計值", "fail", "出現標準化負荷量大於 1 或負的殘差變異", "模型設定或樣本可能有問題，請勿直接採用這個結果。"))
    if low:
        checks.append(check("因素負荷量", "warn", f"低於 .50：{'、'.join(low[:8])}", "請檢查這些指標是否適合代表該變項。"))

    shown = [f"{q['from']}對{q['to']}（β = {nz(q['beta'])}，{pt(q['p'])}）" for q in pstats if q["p"] < .05]
    not_shown = [f"{q['from']}對{q['to']}（β = {nz(q['beta'])}，{pt(q['p'])}）" for q in pstats if not q["p"] < .05]
    inds = [e for e in effects if e["indirect"] is not None]
    text = (f"以最大概似法進行結構方程模式分析（*N* = {n_obs}）。{m['text']}。"
            + (f"達顯著的路徑為：{'、'.join(shown)}。" if shown else "") + (f"未達顯著的路徑為：{'、'.join(not_shown)}。" if not_shown else "")
            + "".join(f"{e['from']}透過{'、'.join(e['via'])}對{e['to']}的間接效果{'達' if e['significant'] else '未達'}顯著（標準化間接效果 = {nz(e['indirect'])}，"
                      f"未標準化 95% CI [{f2(e['ci_low'], 3)}, {f2(e['ci_high'], 3)}]），總效果為 {nz(e['total'])}。" for e in inds)
            + "；".join(f"{n}的解釋量 *R*² = {nz(v)}" for n, v in r2.items()) + "。橫斷資料之路徑方向係依理論設定，不宜逕作因果推論。")
    if k == 3:
        ids = dict(zip(order, ("X", "M", "Y")))
        figure = {"nodes": [{"id": ids[i], "label": names[i]} for i in order], "edges": [{"from": ids[a], "to": ids[b], "label": t} for a, b, t in edges]}
    else:
        figure = {"nodes": [{"id": f"F{i}", "label": n} for i, n in enumerate(names)] + [{"id": v, "label": c} for c, v in alias.items()],
                  "edges": [{"from": f"F{a}", "to": f"F{b}", "label": t} for a, b, t in edges]
                  + [{"from": f"F{i}", "to": alias[c], "label": nz(x)} for i, n in enumerate(names) for c, x in loadings[n].items()], "betweenLabel": "路徑"}
    tables = [*fit_tables(m, note),
              table("結構路徑係數", [("path", "路徑"), ("b", "B", 1), ("se", "SE", 1), ("z", "z", 1), ("p", "p", 1), ("beta", "β")], prow,
                    "\\**p* < .05. \\*\\**p* < .01. \\*\\*\\**p* < .001."),
              table("標準化直接、間接與總效果", [("path", "路徑"), ("d", "直接效果"), ("i", "間接效果"), ("t", "總效果"), ("ci", "未標準化間接效果 [95% CI]")], erow,
                    f"信賴區間以蒙地卡羅法（{DRAWS} 次，seed = {int(p['seed'])}）估計。"),
              table("測量模式", [("f", "潛在變項"), ("item", "觀察指標"), ("beta", "標準化 λ"), ("cr", "CR"), ("ave", "AVE")], mrow),
              table("內生變項解釋量", [("n", "變項"), ("r2", "R²")], [{"n": n, "r2": nz(v)} for n, v in r2.items()])]
    return result(tables, [{"type": "path", "title": "結構模式（標準化係數）", **figure}], checks, text,
                  {**m["stats"], "n": n_obs, "paths": pstats, "effects": effects, "r2": r2, "loadings": loadings})


def _reach(paths, a, b) -> bool:
    return any(x == a and (y == b or _reach(paths, y, b)) for x, y in paths)
