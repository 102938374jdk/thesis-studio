"""文獻匯入、解析、索引。自動擷取的欄位都只是「待核對」建議。"""
from __future__ import annotations

import io
import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import config, db
from ..core import vectors

FIELDS = {
    "type", "title", "authors", "year", "container", "volume", "issue", "pages", "publisher", "doi", "url", "lang",
    "abstract", "keywords", "file_name", "method", "population", "sample_size", "findings", "direction", "notes", "verified",
}
CJK = re.compile(r"[\u3400-\u9fff]")

BIB_TYPES = {
    "article": "article", "book": "book", "inbook": "chapter", "incollection": "chapter", "phdthesis": "thesis",
    "mastersthesis": "thesis", "inproceedings": "conference", "conference": "conference", "online": "web",
}
RIS_TYPES = {
    "JOUR": "article", "BOOK": "book", "CHAP": "chapter", "THES": "thesis", "CONF": "conference", "CPAPER": "conference",
    "ELEC": "web", "WEB": "web",
}


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp950", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def split_author(name: str) -> dict[str, str]:
    name = re.sub(r"\s+", " ", name.replace("{", "").replace("}", "")).strip()
    if "," in name or "，" in name:
        fam, giv = re.split(r"[,，]", name, maxsplit=1)
        return {"family": fam.strip(), "given": giv.strip()}
    if CJK.search(name):
        bare = name.replace(" ", "")
        if len(bare) > 4:
            return {"literal": bare}
        k = 2 if len(bare) == 4 else 1
        return {"family": bare[:k], "given": bare[k:]}
    parts = name.split(" ")
    return {"family": parts[-1], "given": " ".join(parts[:-1])} if len(parts) > 1 else {"literal": name}


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    import bibtexparser
    from bibtexparser.bparser import BibTexParser
    from bibtexparser.customization import convert_to_unicode

    parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False, customization=convert_to_unicode)
    out = []
    for e in bibtexparser.loads(text, parser).entries:
        def g(*ks: str) -> str:
            return next((re.sub(r"\s+", " ", e[k].replace("{", "").replace("}", "")).strip() for k in ks if e.get(k)), "")

        title = g("title")
        if not title:
            continue
        typ = BIB_TYPES.get(e["ENTRYTYPE"].lower(), "other")
        out.append({
            "type": typ, "title": title,
            "authors": [split_author(a) for a in re.split(r"\s+and\s+", e.get("author", "")) if a.strip()],
            "year": g("year", "date")[:4], "container": g("journal", "journaltitle", "booktitle"), "volume": g("volume"),
            "issue": g("number", "issue"), "pages": g("pages"), "publisher": g("publisher", "school", "institution"),
            "doi": g("doi"), "url": g("url"), "abstract": g("abstract"),
            "keywords": [k.strip() for k in re.split(r"[,;；、]", g("keywords")) if k.strip()],
        })
    return out


def parse_ris(text: str) -> list[dict[str, Any]]:
    import rispy

    out = []
    for e in rispy.loads(text):
        title = e.get("title") or e.get("primary_title") or ""
        if not title:
            continue
        sp, ep = e.get("start_page", ""), e.get("end_page", "")
        urls = e.get("urls") or []
        out.append({
            "type": RIS_TYPES.get(e.get("type_of_reference", ""), "other"), "title": title.strip(),
            "authors": [split_author(a) for a in (e.get("authors") or e.get("first_authors") or [])],
            "year": str(e.get("year") or e.get("publication_year") or "")[:4],
            "container": e.get("journal_name") or e.get("secondary_title") or e.get("alternate_title3") or "",
            "volume": str(e.get("volume", "")), "issue": str(e.get("number", "")),
            "pages": f"{sp}-{ep}" if sp and ep else sp, "publisher": e.get("publisher", ""),
            "doi": e.get("doi", ""), "url": urls[0] if urls else e.get("url", ""),
            "abstract": e.get("abstract") or e.get("notes_abstract") or "", "keywords": e.get("keywords") or [],
        })
    return out


def pdf_pages(data: bytes) -> list[tuple[int, str]]:
    """pypdf 快；抽不到字時改用 pdfplumber。"""
    import pypdf

    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise HTTPException(400, "PDF 有密碼保護，無法解析")
        pages = [(i, p.extract_text() or "") for i, p in enumerate(reader.pages, 1)]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"PDF 無法解析：{type(e).__name__}") from e
    if not config.WEB and sum(len(t.strip()) for _, t in pages) < 40 * max(1, len(pages)):
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            alt = [(i, p.extract_text() or "") for i, p in enumerate(pdf.pages, 1)]
        if sum(len(t) for _, t in alt) > sum(len(t) for _, t in pages):
            pages = alt
    return [(i, re.sub(r"(?<=[\u3400-\u9fff，。；：、])[ \t]*\n[ \t]*(?=[\u3400-\u9fff])", "", t)) for i, t in pages]


def guess_biblio(pages: list[tuple[int, str]], filename: str) -> dict[str, Any]:
    head = "\n".join(t for _, t in pages[:2])
    lines = [ln.strip() for ln in head.splitlines() if ln.strip()]
    title = next((ln for ln in lines[:15] if len(ln) >= 8 and not re.search(r"doi|https?:|ISSN|頁|第.{1,4}[卷期]|Vol\.", ln, re.I)),
                 Path(filename).stem)[:200]
    m_doi = re.search(r"10\.\d{4,9}/[^\s，。；]+", head)
    years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", head[:3000])
    abstract = ""
    if m := re.search(r"(?:摘\s*要|Abstract)[\s:：]*(.{40,1800}?)(?=關\s*鍵\s*[詞字]|Key\s*words|\Z)", head, re.S | re.I):
        abstract = re.sub(r"\s+", " ", m[1]).strip()
    kws: list[str] = []
    if m := re.search(r"(?:關\s*鍵\s*[詞字]|Key\s*words?)[\s:：]*([^\n]{2,200})", head, re.I):
        kws = [k.strip(" .。") for k in re.split(r"[、，,;；]", m[1]) if k.strip(" .。")][:8]
    return {
        "type": "article", "title": title, "authors": [], "year": years[0] if years else "",
        "doi": m_doi[0].rstrip(".)") if m_doi else "", "abstract": abstract, "keywords": kws,
    }


POP = ["國小教師", "國中教師", "高中教師", "幼兒園教師", "特教教師", "輔導教師", "教師", "國小學生", "國中生", "高中生", "大學生", "研究生",
       "青少年", "兒童", "家長", "護理師", "諮商心理師", "社工", "老人", "員工",
       "teachers", "adolescents", "undergraduates", "college students", "students", "nurses", "parents", "employees", "children"]


def analyse_text(text: str) -> dict[str, Any]:
    """由摘要／全文規則式推測方法、對象、樣本數、變項與結論方向。"""
    t = text[:6000]
    low = t.lower()
    quant = bool(re.search(r"問卷|迴歸|結構方程|量表|相關分析|變異數分析|regression|survey|questionnaire|structural equation", low))
    qual = bool(re.search(r"訪談|質性|紮根|敘事研究|現象學|民族誌|interview|qualitative|grounded theory", low))
    method = ("review" if re.search(r"後設分析|統合分析|系統性回顧|meta-analy|systematic review", low)
              else "mixed" if re.search(r"混合方法|mixed[- ]method", low) or (quant and qual)
              else "quantitative" if quant else "qualitative" if qual else "")
    pop = next((p for p in POP if p in low), "")
    m = (re.search(r"[Nn]\s*=\s*([\d,]{2,7})", t) or re.search(r"([\d,]{2,7})\s*[位名份]", t)
         or re.search(r"([\d,]{2,7})\s+(?:\w+\s+){0,3}(?:participants|teachers|students|respondents|nurses|adolescents)", t))
    size = int(m[1].replace(",", "")) if m and m[1].strip(",") else None
    neg = re.search(r"負向|負相關|降低|減少|negativ", low)
    pos = re.search(r"正向(?!心理)|正相關|提升|促進|positiv", low)
    null = re.search(r"未達顯著|無顯著|不顯著|no significant|not significant|non-?significant", low)
    direction = "mixed" if (pos and neg) else "null" if null and not (pos or neg) else "positive" if pos else "negative" if neg else ""
    var: list[dict[str, str]] = []
    for role, pat in (
        ("iv", r"以([^，。；、]{2,14})為(?:自變項|預測變項)"), ("dv", r"以([^，。；、]{2,14})為(?:依變項|效標變項|結果變項)"),
        ("mediator", r"以([^，。；、]{2,14})為中介"), ("mediator", r"([\u3400-\u9fff]{2,8})(?:具有|扮演|的)[^，。]{0,6}中介(?:效果|角色|作用)"),
        ("moderator", r"以([^，。；、]{2,14})為調節"),
    ):
        var += [{"name": x.strip(), "role": role} for x in re.findall(pat, t)]
    if m := re.search(r"([\u3400-\u9fff]{2,10})對([\u3400-\u9fff]{2,14}?)(?:具有?|有|之)[^，。]{0,8}(?:影響|預測)", t):
        var += [{"name": re.sub(r"^(?:結果|發現|顯示|指出)+", "", m[1]), "role": "iv"}, {"name": m[2], "role": "dv"}]
    seen: dict[str, dict] = {}
    for v in var:
        if len(v["name"]) >= 2:
            seen.setdefault(v["name"], v)
    sents = re.split(r"(?<=[。.!?！？])\s*", t)
    findings = "".join([s for s in sents if re.search(r"結果|發現|顯示|results|found|showed", s, re.I)][:2]).strip()[:400]
    return {"method": method, "population": pop, "sample_size": size, "direction": direction,
            "variables": list(seen.values())[:8], "findings": findings}


def chunk(pages: list[tuple[int | None, str]], size: int = 500, overlap: int = 80) -> list[tuple[int | None, str]]:
    out = []
    for page, text in pages:
        text = re.sub(r"[ \t]+", " ", text).strip()
        i = 0
        while i < len(text):
            end = min(len(text), i + size)
            if end < len(text):
                cut = max(text.rfind(c, i + size // 2, end) for c in "。.！？\n")
                end = cut + 1 if cut > 0 else end
            if text[i:end].strip():
                out.append((page, text[i:end].strip()))
            if end >= len(text):
                break
            i = max(end - overlap, i + 1)
    return out


def find_duplicate(con: sqlite3.Connection, s: dict[str, Any]) -> int | None:
    norm = lambda x: re.sub(r"\W+", "", x or "").casefold()  # noqa: E731
    for r in con.execute("SELECT id,title,year,doi FROM sources"):
        if s.get("doi") and norm(s["doi"]) == norm(r["doi"]):
            return r["id"]
        if norm(s["title"]) == norm(r["title"]) and (s.get("year") or "") == r["year"]:
            return r["id"]
    return None


def insert(con: sqlite3.Connection, root: Path, s: dict[str, Any], pages: list[tuple[int | None, str]] | None = None) -> int:
    s = {k: v for k, v in s.items() if v not in (None, "")}
    s.setdefault("lang", "zh" if CJK.search(s["title"]) else "en")
    guess = analyse_text(s.get("abstract") or "\n".join(t for _, t in (pages or [])[:3]))
    variables = s.pop("variables", None)
    if variables is None:
        variables = guess["variables"]
    for k in ("method", "population", "sample_size", "direction", "findings"):
        if not s.get(k) and guess[k]:
            s[k] = guess[k]
    sid = con.execute("INSERT INTO sources(title) VALUES(?)", (s["title"],)).lastrowid
    db.update_row(con, "sources", sid, s, FIELDS)
    set_variables(con, sid, variables)
    index(con, root, sid, pages)
    return sid


def set_variables(con: sqlite3.Connection, sid: int, variables: list[dict[str, str]]) -> None:
    con.execute("DELETE FROM source_variables WHERE source_id=?", (sid,))
    con.executemany("INSERT INTO source_variables(source_id,name,role) VALUES(?,?,?)",
                    [(sid, v["name"].strip(), v.get("role") or "other") for v in variables if v.get("name", "").strip()])


def index(con: sqlite3.Connection, root: Path, sid: int, pages: list[tuple[int | None, str]] | None = None) -> None:
    """重建單篇索引。pages=None 時保留原有全文片段、只更新題名摘要片段（idx=0）。"""
    s = get(con, sid)
    head = f"{s['title']}\n{'、'.join(s['keywords'])}\n{s['abstract']}\n{s['findings']}".strip()
    if pages is None:
        con.execute("DELETE FROM source_chunks WHERE source_id=? AND idx=0", (sid,))
    else:
        con.execute("DELETE FROM source_chunks WHERE source_id=?", (sid,))
    con.execute("INSERT INTO source_chunks(source_id,idx,page,text) VALUES(?,0,NULL,?)", (sid, head))
    for i, (page, text) in enumerate(chunk(pages or []), 1):
        con.execute("INSERT INTO source_chunks(source_id,idx,page,text) VALUES(?,?,?,?)", (sid, i, page, text))
    rows = [{"chunk_id": r["id"], "source_id": sid, "text": r["text"]}
            for r in con.execute("SELECT id,text FROM source_chunks WHERE source_id=?", (sid,))]
    vectors.remove_source(root, sid)
    vectors.add(root, rows)


def get(con: sqlite3.Connection, sid: int) -> dict[str, Any]:
    s = db.row_to_dict(con.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone())
    if not s:
        raise HTTPException(404, "找不到文獻")
    s["variables"] = db.all_dicts(con.execute("SELECT name,role FROM source_variables WHERE source_id=?", (sid,)))
    return s


def all_sources(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = db.all_dicts(con.execute("SELECT * FROM sources ORDER BY id"))
    by: dict[int, list] = {}
    for v in con.execute("SELECT source_id,name,role FROM source_variables"):
        by.setdefault(v["source_id"], []).append({"name": v["name"], "role": v["role"]})
    for r in rows:
        r["variables"] = by.get(r["id"], [])
    return rows


def search(con: sqlite3.Connection, root: Path, q: str, mode: str = "hybrid", k: int = 20,
           source_ids: list[int] | None = None) -> list[dict[str, Any]]:
    """fulltext＝FTS5（2 字以下改 LIKE）；vector＝LanceDB；hybrid＝倒數排名融合。"""
    q = q.strip()
    if not q:
        return []
    ranks: dict[int, float] = {}
    exact: set[int] = set()
    if mode in ("fulltext", "hybrid"):
        terms = [t for t in re.split(r"\s+", q) if t]
        if all(len(t) >= 3 for t in terms):
            match = " ".join('"' + t.replace('"', '""') + '"' for t in terms)
            ids = [r[0] for r in con.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY rank LIMIT 60", (match,))]
        else:
            esc = [t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") for t in terms]
            ids = [r[0] for r in con.execute(
                "SELECT id FROM source_chunks WHERE " + " AND ".join(["text LIKE ? ESCAPE '\\'"] * len(esc)) + " LIMIT 60",
                [f"%{t}%" for t in esc])]
        exact = set(ids)
        for i, cid in enumerate(ids):
            ranks[cid] = ranks.get(cid, 0) + 1 / (60 + i)
    if mode in ("vector", "hybrid"):
        for i, h in enumerate(vectors.search(root, q, 40, source_ids)):
            if h["score"] > 0.05:
                ranks[h["chunk_id"]] = ranks.get(h["chunk_id"], 0) + 1 / (60 + i)
    out = []
    for cid, score in sorted(ranks.items(), key=lambda x: -x[1]):
        r = con.execute("SELECT c.id,c.source_id,c.page,c.text,s.title,s.year FROM source_chunks c JOIN sources s ON s.id=c.source_id WHERE c.id=?",
                        (cid,)).fetchone()
        if r is None or (source_ids and r["source_id"] not in source_ids):
            continue
        out.append({**dict(r), "score": round(score, 5), "exact": cid in exact})
        if len(out) >= k:
            break
    return out
