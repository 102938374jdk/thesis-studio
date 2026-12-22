"""量表／訪談大綱草稿、CVI 計算與 docx 匯出。"""
from __future__ import annotations

import io
import re
from math import comb

from fastapi import HTTPException

from ..core.llm import LLMProvider, parse_json

# 句型刻意保持中性（不預設構面是正向或負向），題項內容來自研究者的操作型定義
POSITIVE = [
    "在日常工作中，我的表現符合「{f}」的描述。",        # 行為
    "想到自己的工作時，我能明顯感受到「{f}」。",        # 感受
    "我認為「{f}」符合我目前的想法。",                  # 信念
    "最近一個月，我經常經歷「{f}」。",                  # 頻率
    "遇到相關情境時，我會出現「{f}」的反應。",
    "整體而言，「{f}」是我工作經驗中很真實的一部分。",
]
NEGATIVE = [
    "最近一個月，我很少經歷「{f}」。",
    "「{f}」的描述並不符合我目前的狀況。",
    "遇到相關情境時，我通常不會出現「{f}」的反應。",
]
INTERVIEW_SECTIONS = ("開場", "核心", "追問", "結尾")


def facets(name: str, definition: str) -> list[str]:
    d = re.sub(r"^.*?(?:是指|係指|定義為|指的是|指)", "", definition.strip()).strip("。 ")
    d = re.sub(r"^(?:個體|個人|教師|學生|受試者|受訪者|員工)?(?:在.{1,8}?中)?(?:對於?(?:自己|自身)?)?", "", d)
    d = re.sub(r"(?:之|的)?(?:信念|感受|程度|情形|狀況|知覺|傾向|看法)(?:程度|高低)?$", "", d)
    parts = [p.strip(" 的之能") for p in re.split(r"[、，,；;。]|以及|並且|與|及|和(?!諧)", d)]
    parts = [p for p in parts if 2 <= len(p) <= 30]
    return list(dict.fromkeys(parts)) or [name]


def offline_scale(dims: list[dict], per: int, rev: int, existing: set[str]) -> list[dict]:
    out, seen = [], set(existing)
    for d in dims:
        fs = facets(d["name"], d.get("definition") or "")

        def take(templates: list[str], n: int, reversed_: bool) -> None:
            got = 0
            for i in range(len(templates) * len(fs)):
                if got >= n:
                    return
                # 面向與句型同時輪替，讓前幾題涵蓋不同面向
                text = templates[(i // len(fs) + i) % len(templates)].format(f=fs[i % len(fs)])
                if text not in seen:
                    seen.add(text)
                    out.append({"dimension": d["name"], "text": text, "reversed": reversed_, "probes": []})
                    got += 1

        take(POSITIVE, per - rev, False)
        take(NEGATIVE, rev, True)
    return out


def _as_list(v) -> list[str]:
    if isinstance(v, str):
        v = v.split("\n")
    return [str(x).strip() for x in v or [] if str(x).strip()]


def offline_interview(spec: dict) -> list[dict]:
    topic = str(spec.get("topic") or "").strip()
    questions = _as_list(spec.get("questions")) or ([topic] if topic else [])
    if not questions:
        raise HTTPException(400, "請先填寫訪談主題或研究問題")
    topic = topic or questions[0].rstrip("？?")
    who = str(spec.get("population") or "").strip()

    def item(dim: str, text: str, probes: list[str] | None = None) -> dict:
        return {"dimension": dim, "text": text, "reversed": False, "probes": probes or []}

    out = [item("開場", f"請先簡單介紹您{'身為' + who if who else ''}的背景，以及目前主要負責的工作。",
                ["您擔任這份工作多久了？", f"平常在什麼情況下會接觸到「{topic}」？"])]
    for q in questions:
        out.append(item("核心", f"關於「{q.rstrip('？?。')}」，請談談您自己的經驗。",
                        ["可以舉一個具體的例子嗎？", "當時您有什麼感受？", "後來您怎麼處理？結果如何？"]))
    out += [
        item("追問", f"有沒有哪一次經驗，和您剛才描述的「{topic}」情形很不一樣？", ["您認為差別是什麼造成的？"]),
        item("追問", "在這些經驗裡，有哪些人或資源幫上忙，或反而造成負擔？", ["請舉例說明。"]),
        item("結尾", f"關於「{topic}」，還有什麼是我沒有問到、但您覺得重要的？"),
    ]
    return out


def ai_generate(provider: LLMProvider, kind: str, spec: dict, per: int, rev: int) -> list[dict]:
    shape = "{dimension, text, reversed(布林), probes(字串陣列)}"
    task = (f"每個構面產出 {per} 題 Likert 題項，其中 {rev} 題反向題。" if kind == "scale"
            else f"產出半結構式訪談大綱，dimension 只能是{'、'.join(INTERVIEW_SECTIONS)}。")
    data = parse_json(provider.generate(
        f"你是研究工具編製助理。只輸出 JSON 陣列，每項 {shape}。使用臺灣繁體中文。", f"{task}\n規格：{spec}"))
    allowed = ({d["name"] for d in spec.get("dimensions", [])} if kind == "scale" else set(INTERVIEW_SECTIONS))
    out = []
    for x in data if isinstance(data, list) else []:
        if isinstance(x, dict) and str(x.get("text") or "").strip() and x.get("dimension") in allowed:
            out.append({"dimension": x["dimension"], "text": str(x["text"]).strip(),
                        "reversed": kind == "scale" and x.get("reversed") is True,
                        "probes": _as_list(x.get("probes")) if isinstance(x.get("probes"), list) else []})
    return out


def cvi(items: list[dict], ratings: list[dict]) -> dict:
    experts = sorted({r["expert"] for r in ratings})
    n = len(experts)
    threshold = 1.0 if n <= 5 else 0.78
    rows = []
    for it in items:
        scores = {r["expert"]: r["score"] for r in ratings if r["item_id"] == it["id"]}
        i_cvi = kappa = decision = None
        if scores:
            m, a = len(scores), sum(s >= 3 for s in scores.values())
            i_cvi = a / m
            pc = comb(m, a) * 0.5 ** m
            kappa = (i_cvi - pc) / (1 - pc)
            limit = 1.0 if m <= 5 else 0.78
            decision = "保留" if i_cvi >= limit else "修改" if i_cvi >= 0.70 else "刪除"
        rows.append({"item_id": it["id"], "position": it["position"], "text": it["text"],
                     "dimension": it["dimension"], "scores": scores, "i_cvi": i_cvi, "kappa": kappa,
                     "decision": decision})
    rated = [r["i_cvi"] for r in rows if r["i_cvi"] is not None]
    notes = ["I-CVI 為評 3 或 4 分的專家比例；修正 kappa 以機遇一致性校正。"]
    if n < 3:
        notes.append(f"目前只有 {n} 位專家，CVI 結果不穩定，建議邀請 3 至 10 位專家。")
    if any(len(r["scores"]) < n for r in rows):
        notes.append("部分題項尚有專家未評分，該題僅依已評分者計算。")
    return {
        "experts": experts, "items": rows, "n_experts": n, "threshold": threshold,
        "s_cvi_ave": sum(rated) / len(rated) if rated else None,
        "s_cvi_ua": sum(v == 1 for v in rated) / len(rated) if rated else None,
        "note": "".join(notes),
    }


def _font(style_or_run) -> None:
    from docx.oxml.ns import qn

    style_or_run.font.name = "Times New Roman"
    style_or_run.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "標楷體")


def _table(doc, header: list[str], rows: list[list[str]], widths: list[float]):
    from docx.oxml import OxmlElement
    from docx.shared import Cm

    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.autofit = False
    for i, h in enumerate(header):
        t.rows[0].cells[i].text = h
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))  # 跨頁重複表頭
    for r in rows:
        for cell, v in zip(t.add_row().cells, r):
            cell.text = v
    for row in t.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = Cm(w)
    return t


def export_docx(inst: dict, items: list[dict], kind: str) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    doc = Document()
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        _font(doc.styles[name])
    doc.styles["Normal"].font.size = Pt(12)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    spec = inst.get("spec") or {}
    title = {"survey": "調查問卷", "cvi_form": "專家內容效度審查表", "interview": "半結構式訪談大綱"}[kind]
    doc.add_heading(f"{inst['name']}　{title}", 1).alignment = WD_ALIGN_PARAGRAPH.CENTER
    dims = list(dict.fromkeys(i["dimension"] for i in items))

    if kind == "survey":
        points = int(spec.get("points") or 5)
        labels = [str(x) for x in spec.get("labels") or []]
        if len(labels) != points:
            labels = [str(i) for i in range(1, points + 1)]
        doc.add_paragraph("您好：本問卷僅供學術研究使用，資料以匿名方式處理，您可隨時停止作答。"
                          "請依實際情形，在每一題勾選最符合的選項。")
        w = 8.6 / points
        _table(doc, ["題號", "題目", *labels],
               [[str(n), it["text"], *["□"] * points] for n, it in enumerate(items, 1)],
               [1.2, 7.2, *[w] * points])
    elif kind == "cvi_form":
        doc.add_paragraph("敬請就各題項與所屬構面的相關性評分：1＝不相關，2＝需大幅修改，"
                          "3＝相關但需小幅修改，4＝非常相關。")
        for d in spec.get("dimensions") or []:
            doc.add_paragraph(f"{d.get('name', '')}：{d.get('definition', '')}")
        _table(doc, ["題號", "構面", "題目", "1", "2", "3", "4", "修改意見"],
               [[str(n), it["dimension"], it["text"] + ("（反向題）" if it["reversed"] else ""),
                 "□", "□", "□", "□", ""] for n, it in enumerate(items, 1)],
               [1.1, 1.8, 6.2, 0.7, 0.7, 0.7, 0.7, 5.1])
        doc.add_paragraph("審查委員簽名：＿＿＿＿＿＿　　日期：＿＿＿＿＿＿")
    else:
        for k, label in (("topic", "訪談主題"), ("population", "訪談對象")):
            if spec.get(k):
                doc.add_paragraph(f"{label}：{spec[k]}")
        doc.add_paragraph("訪談前請說明研究目的、錄音與匿名方式，並取得知情同意。")
        n = 0
        for dim in dims:
            doc.add_heading(dim or "訪談題目", 2)
            for it in (i for i in items if i["dimension"] == dim):
                n += 1
                doc.add_paragraph(f"{n}. {it['text']}")
                for p in it["probes"]:
                    doc.add_paragraph(f"追問：{p}").paragraph_format.left_indent = Cm(0.8)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
