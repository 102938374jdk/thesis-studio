"""全文層級：引用雙向比對、Markdown／docx／Pandoc 匯出。"""
from __future__ import annotations

import re
import shutil
import sqlite3
import subprocess
from io import BytesIO
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from fastapi import HTTPException

from .. import db
from ..core import apa, grounding
from . import library as lib

ZH_NUM = "零一二三四五六七八九十"
CENTER, LEFT = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT


def zh_num(n: int) -> str:
    if n <= 10:
        return ZH_NUM[n]
    return ("" if n < 20 else ZH_NUM[n // 10]) + "十" + (ZH_NUM[n % 10] if n % 10 else "")


def load(con: sqlite3.Connection) -> list[dict[str, Any]]:
    chapters = db.all_dicts(con.execute("SELECT * FROM chapters ORDER BY number"))
    for c in chapters:
        c["sections"] = db.all_dicts(con.execute("SELECT * FROM sections WHERE chapter_id=? ORDER BY number", (c["id"],)))
        for s in c["sections"]:
            s["blocks"] = db.all_dicts(con.execute("SELECT * FROM blocks WHERE section_id=? ORDER BY position,id", (s["id"],)))
    return chapters


def citation_report(con: sqlite3.Connection) -> dict[str, Any]:
    sources = lib.all_sources(con)
    by_id = {s["id"]: s for s in sources}
    cited: dict[int, int] = {}
    unknown, unmatched, manual_ok, uncited, todo = [], [], [], [], []
    for c in load(con):
        for s in c["sections"]:
            for b in s["blocks"]:
                if b["type"] == "analysis":
                    continue
                where = {"section_id": s["id"], "block_id": b["id"], "label": f"{c['number']}.{s['number']} {s['title']}"}
                for i in apa.cited_ids(b["text"]):
                    if i in by_id:
                        cited[i] = cited.get(i, 0) + 1
                    else:
                        unknown.append({**where, "text": f"S{i}"})
                for m in grounding.manual_citations(b["text"], sources):
                    if m["source_id"] is None:
                        unmatched.append({**where, "text": m["text"]})
                    else:
                        cited[m["source_id"]] = cited.get(m["source_id"], 0) + 1
                        manual_ok.append({**where, "text": m["text"], "source_id": m["source_id"]})
                uncited += [{**where, "text": t} for t in grounding.check(b["text"], sources)["uncited_claims"]]
                todo += [{**where, "text": t} for t in re.findall(r"【待補[^】]*】", b["text"])]
    used = apa.sort_sources(by_id[i] for i in cited)
    suf = apa.suffixes(used)
    return {
        "references": [{"id": s["id"], "text": apa.reference(s, suf.get(s["id"], "")), "count": cited[s["id"]],
                        "missing_fields": apa.missing_fields(s), "verified": bool(s["verified"])} for s in used],
        "unknown_tokens": unknown, "unmatched_manual": unmatched, "manual_matched": manual_ok, "uncited_claims": uncited,
        "placeholders": todo,
        "never_cited": [{"id": s["id"], "text": apa.reference(s)} for s in apa.sort_sources(sources) if s["id"] not in cited],
        "ok": not (unknown or unmatched),
    }


def link_manual(con: sqlite3.Connection) -> int:
    """把庫中對得到、且整個括號只含一筆的手打引用換成 token。鎖定段落不動。"""
    sources, n = lib.all_sources(con), 0
    for b in db.all_dicts(con.execute("SELECT id,text FROM blocks WHERE locked=0 AND type<>'analysis'")):
        text = b["text"]
        for m in grounding.manual_citations(text, sources):
            t = m["text"]
            if m["source_id"] and re.fullmatch(r"[^，,]+[,，]\s*\d{4}[a-z]?", t):
                new = re.sub(r"[（(]\s*" + re.escape(t) + r"\s*[）)]", f"[@S{m['source_id']}]", text)
                n, text = n + (new != text), new
        if text != b["text"]:
            con.execute("UPDATE blocks SET text=?,updated_at=datetime('now','localtime') WHERE id=?", (text, b["id"]))
    return n


def _analysis(con: sqlite3.Connection, aid: int | None) -> dict[str, Any] | None:
    return db.row_to_dict(con.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()) if aid else None


# ---------------------------------------------------------------- Markdown
def to_markdown(con: sqlite3.Connection, title: str) -> str:
    sources = lib.all_sources(con)
    by_id, rep = {s["id"]: s for s in sources}, citation_report(con)
    suf = apa.suffixes([by_id[r["id"]] for r in rep["references"]])
    out = [f"% {title}", ""]
    for c in load(con):
        out += [f"# 第{zh_num(c['number'])}章　{c['title']}", ""]
        n = 0
        for s in c["sections"]:
            out += [f"## 第{zh_num(s['number'])}節　{s['title']}", ""]
            for b in s["blocks"]:
                if b["type"] == "analysis":
                    a = _analysis(con, b["analysis_id"])
                    for t in (a or {}).get("result", {}).get("tables", []):
                        n += 1
                        cols = t["columns"]
                        cell = lambda x: str(x if x is not None else "").replace("|", "\\|")  # noqa: E731
                        out += [f"**表 {c['number']}-{n}**", "", t["title"], "", "| " + " | ".join(cell(x["label"]) for x in cols) + " |",
                                "|" + "---|" * len(cols)]
                        out += ["| " + " | ".join(cell(r.get(x["key"])) for x in cols) + " |" for r in t["rows"]]
                        out += ["", *([f"*註*：{t['note']}", ""] if t.get("note") else [])]
                    continue
                text = apa.render(b["text"], by_id, suf)
                pre = {"heading": "### ", "quote": "> "}.get(b["type"], "")
                out += [pre + text, ""]
    out += ["# 參考文獻", ""] + [x for r in rep["references"] for x in (r["text"], "")]
    return "\n".join(out)


# ---------------------------------------------------------------- docx
def _font(run_or_style, size: float | None = None, bold: bool | None = None, italic: bool | None = None) -> None:
    f = run_or_style.font
    f.name = "Times New Roman"
    rpr = run_or_style.element.get_or_add_rPr() if hasattr(run_or_style.element, "get_or_add_rPr") else run_or_style._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for k in list(fonts.attrib):
        if "Theme" in k or "theme" in k:
            del fonts.attrib[k]
    for a in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(a), "Times New Roman")
    fonts.set(qn("w:eastAsia"), "標楷體")
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic


def _rich(p, text: str, size: float | None = None) -> None:
    text = text.replace("\\*", "\ue000")  # \* 是字面星號（顯著標記）
    for part in re.split(r"(\*\*.+?\*\*|\*[^*\n]+?\*)", text):
        if not part:
            continue
        bold, ital = part.startswith("**") and len(part) > 4, False
        if bold:
            part = part[2:-2]
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            part, ital = part[1:-1], True
        _font(p.add_run(part.replace("\ue000", "*")), size, bold or None, ital or None)


def _field(p, code: str, placeholder: str = "") -> None:
    for kind, txt in (("begin", None), (None, code), ("separate", None), ("text", placeholder), ("end", None)):
        r = p.add_run()
        _font(r)
        if kind in ("begin", "separate", "end"):
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
        elif kind is None:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = txt
        else:
            e = OxmlElement("w:t")
            e.text = placeholder
        r._r.append(e)


def _borders(cell, **edges: int) -> None:
    pr = cell._tc.get_or_add_tcPr()
    b = pr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders")
        pr.append(b)
    for edge, sz in edges.items():
        e = OxmlElement(f"w:{edge}")
        for k, v in (("val", "single"), ("sz", str(sz)), ("space", "0"), ("color", "000000")):
            e.set(qn(f"w:{k}"), v)
        b.append(e)


def three_line_table(doc, number: str, t: dict[str, Any]) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    _rich(p, f"**{number}**")
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    _rich(p, t["title"])
    cols = t["columns"]
    tb = doc.add_table(rows=1 + len(t["rows"]), cols=len(cols))
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    weights = [2.2 if c.get("align") == "left" else 1 for c in cols]  # 文字欄較寬，避免變項名稱折行
    for j, x in enumerate(weights):
        for cell in tb.columns[j].cells:
            cell.width = int(Cm(15.5) * x / sum(weights))
    size = 10.5 if len(cols) <= 7 else 9
    for j, c in enumerate(cols):
        cell = tb.cell(0, j)
        _rich(cell.paragraphs[0], f"*{c['label']}*" if c.get("italic") else c["label"], size)
        _borders(cell, top=12, bottom=6)
    for i, row in enumerate(t["rows"], 1):
        for j, c in enumerate(cols):
            v = row.get(c["key"])
            _rich(tb.cell(i, j).paragraphs[0], "" if v is None else str(v), size)
    for j, c in enumerate(cols):
        for i in range(len(t["rows"]) + 1):
            tb.cell(i, j).paragraphs[0].alignment = LEFT if c.get("align") == "left" else CENTER
        if t["rows"]:
            _borders(tb.cell(len(t["rows"]), j), bottom=12)
    hdr = OxmlElement("w:tblHeader")
    tb.rows[0]._tr.get_or_add_trPr().append(hdr)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(12)
    if t.get("note"):
        _rich(p, f"*註*：{t['note']}", 10)


def to_docx(con: sqlite3.Connection, title: str, cover: dict[str, str]) -> bytes:
    sources = lib.all_sources(con)
    by_id, rep = {s["id"]: s for s in sources}, citation_report(con)
    suf = apa.suffixes([by_id[r["id"]] for r in rep["references"]])
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin = sec.bottom_margin = sec.right_margin = Cm(2.5)
    sec.left_margin = Cm(3)
    _font(doc.styles["Normal"], 12)
    pf = doc.styles["Normal"].paragraph_format
    pf.line_spacing_rule, pf.space_after, pf.space_before = WD_LINE_SPACING.ONE_POINT_FIVE, Pt(0), Pt(0)
    for lv, size in ((1, 20), (2, 16), (3, 14)):
        st = doc.styles[f"Heading {lv}"]
        _font(st, size, True)
        st.font.color.rgb = RGBColor(0, 0, 0)
        st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(12), Pt(12)
        st.paragraph_format.alignment = LEFT if lv == 3 else CENTER

    # 封面
    for key, size, gap in (("university", 22, 24), ("department", 18, 12), ("degree", 18, 72)):
        if cover.get(key):
            p = doc.add_paragraph()
            p.alignment, p.paragraph_format.space_after = CENTER, Pt(gap)
            _font(p.add_run(cover[key]), size, True)
    p = doc.add_paragraph()
    p.alignment, p.paragraph_format.space_after = CENTER, Pt(120)
    _font(p.add_run(title), 22, True)
    for key, label in (("author", "研究生"), ("advisor", "指導教授"), ("date", "")):
        if cover.get(key):
            p = doc.add_paragraph()
            p.alignment = CENTER
            _font(p.add_run(f"{label}：{cover[key]}" if label else cover[key]), 16)
    doc.add_page_break()
    p = doc.add_paragraph()
    p.alignment = CENTER
    _font(p.add_run("目次"), 20, True)
    _field(doc.add_paragraph(), r'TOC \o "1-3" \h \z \u', "（在 Word 按 F9 或右鍵「更新功能變數」產生目次）")

    # 正文另起一節，頁碼由 1 起
    body = doc.add_section(WD_SECTION.NEW_PAGE)
    num = OxmlElement("w:pgNumType")
    num.set(qn("w:start"), "1")
    body._sectPr.append(num)
    body.footer.is_linked_to_previous = False
    fp = body.footer.paragraphs[0]
    fp.alignment = CENTER
    _field(fp, "PAGE", "1")

    for ci, c in enumerate(load(con)):
        h = doc.add_heading(f"第{zh_num(c['number'])}章　{c['title']}", 1)
        h.paragraph_format.page_break_before = ci > 0
        n = 0
        for s in c["sections"]:
            doc.add_heading(f"第{zh_num(s['number'])}節　{s['title']}", 2)
            for b in s["blocks"]:
                if b["type"] == "analysis":
                    a = _analysis(con, b["analysis_id"])
                    for t in (a or {}).get("result", {}).get("tables", []):
                        n += 1
                        three_line_table(doc, f"表 {c['number']}-{n}", t)
                    continue
                text = apa.render(b["text"], by_id, suf)
                if b["type"] == "heading":
                    doc.add_heading(text, 3)
                elif b["type"] == "list":
                    for ln in text.splitlines():
                        p = doc.add_paragraph(style="List Bullet")
                        _rich(p, re.sub(r"^\s*[-•]\s*", "", ln))
                else:
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    if b["type"] == "quote":
                        p.paragraph_format.left_indent = p.paragraph_format.right_indent = Cm(1.27)
                    else:
                        p.paragraph_format.first_line_indent = Pt(24)
                    _rich(p, text)
    h = doc.add_heading("參考文獻", 1)
    h.paragraph_format.page_break_before = True
    for r in rep["references"]:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Pt(24), Pt(-24)
        _rich(p, r["text"])
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def pandoc(md: str, fmt: str, out: Path) -> None:
    exe = shutil.which("pandoc")
    if not exe:
        raise HTTPException(501, "這台電腦沒有安裝 Pandoc；docx 與 Markdown 匯出不需要它。安裝：winget install JohnMacFarlane.Pandoc")
    r = subprocess.run([exe, "-f", "markdown", "-t", fmt, "-s", "-o", str(out)], input=md, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    if r.returncode:
        raise HTTPException(500, f"Pandoc 失敗：{r.stderr[:300]}")
