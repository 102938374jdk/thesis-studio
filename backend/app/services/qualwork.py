"""質性研究的彙整工作：資料類型與出處、三級編碼表、一致性、飽和、共現、找文字、品質檢查與匯出。"""
from __future__ import annotations

import csv
import io
import re
import sqlite3
from itertools import combinations
from typing import Any

from fastapi import HTTPException

from .. import db
from .coding import interviewee_sentences

SOURCES = {"interview": ("訪談", "訪"), "focus": ("焦點團體", "焦"), "observation": ("觀察紀錄", "觀"),
           "document": ("文件", "文"), "reflection": ("省思札記", "省"), "open": ("開放式問卷", "問")}
ROLES = {"causal": "因果條件", "phenomenon": "核心現象", "context": "脈絡條件", "intervening": "中介條件",
         "strategy": "行動策略", "consequence": "結果"}
MEMOS = {"memo": "分析備忘", "reflection": "研究省思", "decision": "決定紀錄", "member_check": "受訪者確認", "peer": "同儕討論"}
TABLES = {"participants": "受訪者與資料一覽", "codebook": "編碼簿", "themes": "主題、類別與編碼", "sources": "各主題的資料來源",
          "paradigm": "主軸編碼典範模式", "saturation": "編碼飽和情形", "agreement": "編碼一致性"}
BACKGROUND = ("date", "place", "minutes", "kind")  # attributes 中不屬於受訪者背景的鍵


# 網頁版的統計套件是用到才載入，這裡不可匯入 app.stats；以下與 stats.base 的格式相同
def nz(x: float | None) -> str:
    """兩位小數、不寫前導零。"""
    return "—" if x is None else f"{x:.2f}".replace("-0.", "-.").removeprefix("0") if abs(x) < .995 else f"{x:.2f}"


def table(title: str, columns: list[tuple[str, str]], rows: list[dict], note: str) -> dict:
    return {"title": title, "rows": rows, "note": note,
            "columns": [{"key": k, "label": l, "align": "right" if i else "left"} for i, (k, l) in enumerate(columns)]}


def result(tables: list[dict], text: str) -> dict:
    return {"tables": tables, "figures": [], "checks": [], "text": text, "stats": {}}


def docx_text(data: bytes) -> str:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # 壞檔可能丟出 zip、XML 或 KeyError
        raise HTTPException(400, "讀不到這個檔案。請用 .docx；舊的 .doc 請先在 Word 另存成 .docx") from e
    lines: list[str] = []
    for block in doc.iter_inner_content():
        if hasattr(block, "rows"):
            for row in block.rows:
                cells = list(dict.fromkeys(c.text.strip() for c in row.cells))
                lines.append("　".join(c for c in cells if c))
        else:
            lines.append(block.text)
    return "\n".join(lines).strip()


def transcripts(con: sqlite3.Connection) -> list[dict]:
    """依日期排序；沒填日期的照匯入順序排在後面。"""
    rows = db.all_dicts(con.execute("SELECT * FROM transcripts ORDER BY id"))
    return sorted(rows, key=lambda t: (not t["attributes"].get("date"), str(t["attributes"].get("date", ""))))


def kind_of(t: dict) -> str:
    k = t["attributes"].get("kind")
    return k if k in SOURCES else "interview"


def who(t: dict) -> str:
    return t["participant"] or t["title"]


def ref(t: dict, start: int) -> str:
    """出處編號：資料類型-代號-日期-第幾段，例「訪-T01-20261120-12」。段號同匯出的逐字稿附錄。"""
    parts = [SOURCES[kind_of(t)][1], who(t), re.sub(r"\D", "", str(t["attributes"].get("date", ""))),
             str(t["text"].count("\n", 0, start) + 1)]
    return "-".join(p for p in parts if p)


def esc(s: Any) -> str:
    """表格內的星號是斜體標記，使用者文字要跳脫；換行改空格。"""
    return re.sub(r"\s*\n\s*", " ", str(s)).replace("*", "\\*")


def codes(con: sqlite3.Connection) -> list[dict]:
    """依樹狀順序，附 path（由上到下的名稱）與 below（自己和子孫的 id）。"""
    rows = db.all_dicts(con.execute(
        "SELECT c.*, COALESCE(n.include,'') AS include, COALESCE(n.exclude,'') AS exclude, COALESCE(n.role,'') AS role "
        "FROM codes c LEFT JOIN code_notes n ON n.code_id=c.id ORDER BY c.id"))
    out: list[dict] = []

    def walk(parent: int | None, path: list[str]) -> list[int]:
        ids: list[int] = []
        for c in rows:
            if c["parent_id"] == parent:
                c["path"] = [*path, c["name"]]
                out.append(c)
                c["below"] = [c["id"], *walk(c["id"], c["path"])]
                ids += c["below"]
        return ids

    walk(None, [])
    return out


def _codings(con: sqlite3.Connection, which: str = "codings") -> list[dict]:
    return db.all_dicts(con.execute(f'SELECT * FROM {which} ORDER BY transcript_id,start,id'))


# ── 一致性 ────────────────────────────────────────────────────────────
def _kappa(both: int, a: int, b: int, n: int) -> float | None:
    if not n:
        return None
    po, pe = (n - a - b + 2 * both) / n, (a * b + (n - a) * (n - b)) / n**2
    return None if pe >= 1 else (po - pe) / (1 - pe)


def agreement(con: sqlite3.Connection) -> dict:
    """以「句子」為單位比對兩位編碼者。只看第二位編過的逐字稿。

    相互同意度 = 2M/(N1+N2)；信度 = 2×同意度/(1+同意度)（內容分析常用公式，兩位編碼者）。"""
    second = _codings(con, "second_codings")
    tids = {g["transcript_id"] for g in second}
    first = [g for g in _codings(con) if g["transcript_id"] in tids]
    ts = {t["id"]: t for t in transcripts(con) if t["id"] in tids}
    names = {c["id"]: c["name"] for c in codes(con)}
    units = [(tid, *u) for tid, t in ts.items() for u in interviewee_sentences(t["text"], 1)]

    def marks(rows: list[dict]) -> dict[int, set[int]]:
        out: dict[int, set[int]] = {}
        for g in rows:
            for i, (tid, s, e, _) in enumerate(units):
                overlap = min(e, g["end"]) - max(s, g["start"])
                if tid == g["transcript_id"] and overlap > 0 and overlap * 2 >= min(e - s, g["end"] - g["start"]):
                    out.setdefault(g["code_id"], set()).add(i)
        return out

    a, b = marks(first), marks(second)
    used = [c for c in names if c in a or c in b]
    rows, diff = [], []
    for c in used:
        x, y = a.get(c, set()), b.get(c, set())
        m = len(x & y)
        rows.append({"code_id": c, "name": names[c], "first": len(x), "second": len(y), "both": m,
                     "agree": 2 * m / (len(x) + len(y)), "kappa": _kappa(m, len(x), len(y), len(units))})
        diff += [{"transcript_id": units[i][0], "ref": ref(ts[units[i][0]], units[i][1]), "quote": units[i][3], "code": names[c],
                  "only": "first" if i in x else "second", "start": units[i][1]} for i in x ^ y]
    m, n1, n2 = (sum(r[k] for r in rows) for k in ("both", "first", "second"))
    agree = 2 * m / (n1 + n2) if n1 + n2 else None
    return {"transcripts": [{"id": t["id"], "name": who(t)} for t in ts.values()], "units": len(units), "codes": rows,
            "agree": agree, "reliability": None if agree is None else 2 * agree / (1 + agree),
            "kappa": _kappa(m, n1, n2, len(units) * len(used)),
            "differences": sorted(diff, key=lambda d: (d["transcript_id"], d["start"]))[:200]}


# ── 飽和、共現、找文字 ─────────────────────────────────────────────────
def saturation(con: sqlite3.Connection) -> list[dict]:
    seen: set[int] = set()
    used: dict[int, set[int]] = {}
    for g in _codings(con):
        used.setdefault(g["transcript_id"], set()).add(g["code_id"])
    names = {c["id"]: c["name"] for c in codes(con)}
    out = []
    for t in transcripts(con):
        mine = used.get(t["id"])
        if not mine:
            continue  # 還沒編碼的不能算「沒有新編碼」
        new = mine - seen
        seen |= mine
        out.append({"id": t["id"], "name": who(t), "codes": len(mine), "new": len(new), "total": len(seen),
                    "new_names": [names[c] for c in sorted(new)]})
    return out


def cooccurrence(con: sqlite3.Connection) -> list[dict]:
    names = {c["id"]: c["name"] for c in codes(con)}
    by: dict[int, list[dict]] = {}
    for g in _codings(con):
        by.setdefault(g["transcript_id"], []).append(g)
    n: dict[tuple[int, int], int] = {}
    for rows in by.values():
        for x, y in combinations(rows, 2):
            if x["code_id"] != y["code_id"] and x["start"] < y["end"] and y["start"] < x["end"]:
                k = (min(x["code_id"], y["code_id"]), max(x["code_id"], y["code_id"]))
                n[k] = n.get(k, 0) + 1
    return [{"a": names[a], "b": names[b], "n": v} for (a, b), v in sorted(n.items(), key=lambda kv: -kv[1])[:30]]


def search(con: sqlite3.Connection, q: str) -> list[dict]:
    """找出含任一關鍵詞（空白分隔）的句子。"""
    words = [w for w in q.split() if w]
    if not words:
        raise HTTPException(400, "請輸入要找的字詞")
    names = {c["id"]: c["name"] for c in codes(con)}
    done = _codings(con)
    out = []
    for t in transcripts(con):
        mine = [g for g in done if g["transcript_id"] == t["id"]]
        for s, e, sent in interviewee_sentences(t["text"], 1):
            if any(w.lower() in sent.lower() for w in words):
                out.append({"transcript_id": t["id"], "start": s, "end": e, "quote": sent, "ref": ref(t, s),
                            "codes": list(dict.fromkeys(names[g["code_id"]] for g in mine if g["start"] < e and s < g["end"]))})
    return out[:300]


# ── 可放進論文的表 ─────────────────────────────────────────────────────
def build(con: sqlite3.Connection, kind: str) -> dict:
    """回傳與量化分析相同的 result 結構，寫作頁與 Word 匯出就能直接使用。"""
    if kind not in TABLES:
        raise HTTPException(400, "沒有這種表格")
    title, ts, cs, gs = TABLES[kind], transcripts(con), codes(con), _codings(con)
    by_t = {t["id"]: t for t in ts}
    text, note, cols, rows = "", "", [], []
    in_code = lambda c: [g for g in gs if g["code_id"] in c["below"]]  # noqa: E731

    if kind == "participants":
        extra = list(dict.fromkeys(k for t in ts for k, v in t["attributes"].items() if k not in BACKGROUND and v))
        opt = [(k, l) for k, l in (("date", "日期"), ("place", "地點"), ("minutes", "時間（分）")) if any(t["attributes"].get(k) for t in ts)]
        cols = [("who", "代號"), ("kind", "資料類型"), *[(f"x{i}", esc(k)) for i, k in enumerate(extra)], *opt, ("n", "字數")]
        rows = [{"who": esc(who(t)), "kind": SOURCES[kind_of(t)][0], **{f"x{i}": esc(t["attributes"].get(k) or "—") for i, k in enumerate(extra)},
                 **{k: esc(t["attributes"].get(k) or "—") for k, _ in opt}, "n": str(len(t["text"]))} for t in ts]
        note = "代號為化名，以保護受訪者隱私。"
    elif kind == "codebook":
        cols = [("name", "編碼"), ("desc", "定義"), ("inc", "什麼情況要標"), ("exc", "什麼情況不標"), ("ex", "例句")]
        for c in cs:
            q = next((g["quote"] for g in gs if g["code_id"] == c["id"]), "")
            rows.append({"name": "　" * (len(c["path"]) - 1) + esc(c["name"]), "desc": esc(c["description"] or "—"), "inc": esc(c["include"] or "—"),
                         "exc": esc(c["exclude"] or "—"), "ex": f"「{esc(q[:60])}{'…' if len(q) > 60 else ''}」" if q else "—"})
    elif kind == "themes":
        cols = [("a", "主題"), ("b", "類別"), ("c", "編碼"), ("n", "次數"), ("p", "來源數"), ("q", "代表引述")]
        last: list[str] = []
        for c in cs:
            if len(c["below"]) > 1 and not any(g["code_id"] == c["id"] for g in gs):
                continue  # 只有分類用途的上層編碼，由下層列出
            mine, path = [g for g in gs if g["code_id"] == c["id"]], c["path"]
            cells = [path[0], path[1] if len(path) > 2 else "", "＞".join(path[2:]) if len(path) > 2 else path[1] if len(path) > 1 else ""]
            best = max(mine, key=lambda g: min(len(g["quote"]), 60), default=None)
            q = f"「{esc(best['quote'][:60])}{'…' if len(best['quote']) > 60 else ''}」（{esc(ref(by_t[best['transcript_id']], best['start']))}）" if best else "—"
            same = [last[:i + 1] == cells[:i + 1] for i in range(2)] if last else [False, False]
            rows.append({"a": "" if same[0] else esc(cells[0]), "b": "" if same[1] else esc(cells[1] or "—"), "c": esc(cells[2] or "—"),
                         "n": str(len(mine)), "p": str(len({who(by_t[g['transcript_id']]) for g in mine})), "q": q})
            last = cells
        note = "次數是被標記的段落數，不代表重要程度；來源數是有幾位受訪者或幾種紀錄提到。"
    elif kind == "sources":
        kinds = [k for k in SOURCES if any(kind_of(t) == k for t in ts)]
        cols = [("name", "主題"), *[(k, SOURCES[k][0]) for k in kinds], ("n", "來源種類")]
        for c in (c for c in cs if c["parent_id"] is None):
            n = {k: sum(kind_of(by_t[g["transcript_id"]]) == k for g in in_code(c)) for k in kinds}
            rows.append({"name": esc(c["name"]), **{k: str(v) for k, v in n.items()}, "n": str(sum(v > 0 for v in n.values()))})
        note = "數字為編碼段落數（含下層編碼）。"
    elif kind == "paradigm":
        cols = [("role", "角色"), ("name", "編碼"), ("desc", "內容"), ("n", "次數")]
        for r, label in ROLES.items():
            for i, c in enumerate(c for c in cs if c["role"] == r):
                rows.append({"role": "" if i else label, "name": esc(c["name"]), "desc": esc(c["description"] or "—"), "n": str(len(in_code(c)))})
    elif kind == "saturation":
        data = saturation(con)
        cols = [("i", "順序"), ("who", "資料"), ("codes", "用到的編碼"), ("new", "新出現的編碼"), ("total", "累計編碼")]
        rows = [{"i": str(i), "who": esc(d["name"]), **{k: str(d[k]) for k in ("codes", "new", "total")}} for i, d in enumerate(data, 1)]
        tail = next((i for i, d in enumerate(reversed(data)) if d["new"]), len(data))
        if tail:
            text = f"依資料蒐集順序檢視編碼，累計 {data[-1]['total']} 個編碼；最後 {tail} 份資料未再出現新編碼。"
    else:
        a = agreement(con)
        cols = [("name", "編碼"), ("first", "編碼者一"), ("second", "編碼者二"), ("both", "一致"), ("agree", "相互同意度"), ("k", "κ")]
        rows = [{"name": esc(r["name"]), **{k: str(r[k]) for k in ("first", "second", "both")}, "agree": nz(r["agree"]), "k": nz(r["kappa"])} for r in a["codes"]]
        note = f"以句子為單位，共 {a['units']} 句。相互同意度 = 2*M* /（*N*₁ + *N*₂）。"
        if a["agree"] is not None:
            text = (f"由兩位編碼者各自編碼 {len(a['transcripts'])} 份資料（共 {a['units']} 句），整體相互同意度為 {nz(a['agree'])}，"
                    f"編碼者間信度為 {nz(a['reliability'])}，Cohen's κ = {nz(a['kappa'])}。")
    if not rows:
        raise HTTPException(400, {"participants": "還沒有逐字稿", "paradigm": "還沒有編碼設定主軸角色，請到編碼的「編輯」裡選",
                                  "agreement": "還沒有第二位編碼者的資料", "saturation": "還沒有編碼過的逐字稿"}.get(kind, "還沒有編碼"))
    t = table(title, cols, rows, note)
    wide = {"desc", "inc", "exc", "ex", "q", "c", "b", "kind"} | ({"name"} if kind == "paradigm" else set())
    for c in t["columns"]:
        if c["key"] in wide:
            c["align"] = "left"
    return result([t], text=text)


def save_table(con: sqlite3.Connection, kind: str) -> int:
    """同一種表只留一份；重存會更新，已插入論文的地方跟著變。"""
    res, key = db.dumps(build(con, kind)), f"qual_{kind}"
    old = con.execute("SELECT id FROM analyses WHERE kind=?", (key,)).fetchone()
    if old:
        con.execute("UPDATE analyses SET result_json=? WHERE id=?", (res, old["id"]))
        return old["id"]
    return con.execute("INSERT INTO analyses(kind,title,result_json) VALUES(?,?,?)", (key, f"質性：{TABLES[kind]}", res)).lastrowid


# ── 步驟與品質檢查 ─────────────────────────────────────────────────────
def overview(con: sqlite3.Connection) -> dict:
    ts, cs, gs = transcripts(con), codes(con), _codings(con)
    count = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    memo = {r[0]: r[1] for r in con.execute("SELECT kind,COUNT(*) FROM memos GROUP BY kind")}
    coded = {g["transcript_id"] for g in gs}
    kinds = {kind_of(t) for t in ts}
    grouped = sum(c["parent_id"] is not None for c in cs)
    tables = count("SELECT COUNT(*) FROM analyses WHERE kind LIKE 'qual_%'")
    steps = [
        ("把資料放進來", "list", bool(ts), f"{len(ts)} 份資料" if ts else "匯入訪談逐字稿、觀察紀錄或札記，名字會先遮起來。"),
        ("讀資料、貼標籤", "code", bool(ts) and len(coded) == len(ts),
         f"{len(ts)} 份中標了 {len(coded)} 份" if ts else "反白一段話，取個短名稱，例如「家長壓力」。論文裡叫「開放編碼」。"),
        ("把像的標籤歸成一類", "code", grouped > 0, f"{grouped} 個標籤已歸類" if grouped else "在標籤的「編輯」選上一層。論文裡叫「主軸編碼」。"),
        ("找出最重要的主題", "code", any(c["level"] == "selective" for c in cs), "把最上層的標籤層級改成「選擇性」，並寫下它在說什麼故事。"),
        ("檢查可不可信", "check", count("SELECT COUNT(*) FROM second_codings") > 0, "請另一個人也標幾份，看兩人標得像不像。"),
        ("做成表放進論文", "tables", tables > 0, f"已存 {tables} 張表" if tables else "在「表格」分頁按「存起來」，寫作頁就能插入。"),
    ]
    sat, agree = saturation(con), agreement(con)
    interviews = sum(kind_of(t) in ("interview", "focus") for t in ts)
    undefined = [c["name"] for c in cs if not c["description"].strip()]
    checks = [
        ("資料來源不只一種", "三角檢證", len(kinds) > 1,
         f"目前有：{'、'.join(SOURCES[k][0] for k in SOURCES if k in kinds) or '無'}。訪談之外再加觀察、文件或札記，互相印證。"),
        ("兩個人標得像不像", "編碼者間一致性", (agree["agree"] or 0) >= .8,
         f"相互同意度 {nz(agree['agree'])}（一般希望 .80 以上）。" if agree["agree"] is not None else "還沒有第二位編碼者的資料。"),
        ("再訪談也沒有新東西", "理論飽和", len(sat) > 2 and not any(d["new"] for d in sat[-2:]),
         f"最後兩份新出現 {sum(d['new'] for d in sat[-2:])} 個標籤。" if len(sat) > 2 else "至少要標完 3 份才看得出來。"),
        ("給受訪者看過", "受訪者檢核", bool(interviews) and memo.get("member_check", 0) >= interviews,
         f"{interviews} 份訪談，已記錄 {memo.get('member_check', 0)} 次確認。在「研究手札」記下日期和對方的回覆。"),
        ("每個標籤都有定義", "編碼簿", bool(cs) and not undefined,
         f"還有 {len(undefined)} 個沒寫定義：{'、'.join(undefined[:5])}{'…' if len(undefined) > 5 else ''}" if undefined else "都寫好了。" if cs else "還沒有標籤。"),
        ("留下思考過程", "研究手札與稽核軌跡", sum(memo.values()) >= 3, f"手札 {sum(memo.values())} 則。記下為什麼這樣歸類、改過什麼。"),
        ("和同學或老師討論過", "同儕檢核", memo.get("peer", 0) > 0, f"討論紀錄 {memo.get('peer', 0)} 則。"),
        ("找過相反的例子", "反例分析", count("SELECT COUNT(*) FROM deviant_cases") > 0, "在「混合方法」頁的矛盾案例記錄說法不一樣的人。"),
    ]
    return {"steps": [dict(zip(("title", "tab", "done", "detail"), s)) for s in steps],
            "checks": [dict(zip(("title", "term", "done", "detail"), c)) for c in checks]}


# ── 匯出 ──────────────────────────────────────────────────────────────
def coded_csv(con: sqlite3.Connection) -> bytes:
    ts, paths = {t["id"]: t for t in transcripts(con)}, {c["id"]: c["path"] for c in codes(con)}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["出處", "代號", "資料類型", "編碼", "編碼路徑", "引述", "備註"])
    for g in _codings(con):
        t = ts[g["transcript_id"]]
        row = [ref(t, g["start"]), who(t), SOURCES[kind_of(t)][0], paths[g["code_id"]][-1], "＞".join(paths[g["code_id"]]), g["quote"], g["memo"]]
        w.writerow(["'" + v if v[:1] in ("=", "+", "-", "@") else v for v in row])  # 避免 Excel 當成公式
    return buf.getvalue().encode("utf-8-sig")


def export_docx(con: sqlite3.Connection, kind: str) -> bytes:
    from docx import Document
    from docx.shared import Cm, Pt

    from . import manuscript as ms

    doc = Document()
    for name in ("Normal", "Heading 1", "Heading 2"):
        ms._font(doc.styles[name])
    doc.styles["Normal"].font.size = Pt(12)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.5)
    if kind == "transcripts":
        rows = transcripts(con)
        if not rows:
            raise HTTPException(400, "還沒有逐字稿")
        for t in rows:
            doc.add_heading(f"{SOURCES[kind_of(t)][0]}　{who(t)}　{t['attributes'].get('date', '')}".strip(), 1)
            for i, line in enumerate(t["text"].split("\n"), 1):
                if line.strip():
                    doc.add_paragraph(f"{i:03d}　{line}")
    elif kind == "memos":
        rows = db.all_dicts(con.execute("SELECT * FROM memos ORDER BY date,id"))
        if not rows:
            raise HTTPException(400, "還沒有手札")
        doc.add_heading("研究手札", 1)
        for m in rows:
            doc.add_heading(f"{m['date']}　{MEMOS.get(m['kind'], '')}　{m['title']}".strip(), 2)
            for line in m["text"].split("\n"):
                doc.add_paragraph(line)
    else:
        for i, t in enumerate(build(con, kind)["tables"], 1):
            ms.three_line_table(doc, f"表 {i}", t)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
