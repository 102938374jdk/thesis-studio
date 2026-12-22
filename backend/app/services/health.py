"""寫作健康度；同時提供 graph／reviews 共用的正文讀取工具。"""
from __future__ import annotations

import re

from .. import db
from ..core import apa, grounding

PROSE = ("paragraph", "quote", "list")
_SENT = re.compile(r"[^。！？!?\n]+[。！？!?」』）)]*")
LONG = 80

# (分類, 顯示詞, 規則, 全文容許次數, 建議)
LEXICON = [
    ("套語", "值得注意的是", r"值得(?:注意|關注|留意)的是", 0, "直接陳述要點，刪去提示語。"),
    ("套語", "綜上所述", r"綜上所述|總而言之|總的來說", 1, "全文保留一兩處即可；改用具體的歸納句開頭。"),
    ("套語", "換言之", r"換言之|換句話說", 2, "若前句已清楚，不必再換句重述。"),
    ("套語", "在當今社會", r"在(?:當今|現今)(?:的)?(?:社會|時代)|在這個.{0,8}的時代", 0, "改寫具體時間、政策或現場狀況。"),
    ("套語", "隨著…的發展", r"隨著[^，。]{1,20}(?:快速|蓬勃|迅速|不斷|日益)(?:的)?(?:發展|進步|變遷|普及)", 0,
     "指出是哪一項改變、何時發生，並附來源。"),
    ("誇飾", "至關重要", r"至關重要|舉足輕重|不可或缺|不容忽視|毋庸置疑", 0, "說明重要在哪裡，或以研究數據支持。"),
    ("誇飾", "具有重要意義", r"具有(?:十分|極為|非常)?重要的?意義|提供了?(?:寶貴|重要)的(?:參考|啟示|見解)", 0,
     "寫出對誰、在什麼決策上有用。"),
    ("誇飾", "全方位", r"全方位|全面性地", 0, "列出實際涵蓋的面向。"),
    ("句式", "深入探討", r"深入(?:地)?(?:探討|探究|剖析|分析)", 1, "改為「探討」「檢驗」「比較」等具體動詞。"),
    ("句式", "不僅…更…", r"不(?:僅僅?|只是?|但)[^。！？\n]{1,40}?[，,]\s*(?:更|還|也|亦|而且|同時)", 1,
     "兩件事分開直述，避免固定遞進句型。"),
    ("句式", "扮演著…的角色", r"(?:扮演|發揮)著?[^。，\n]{0,20}?(?:角色|作用)", 0, "直接寫它做了什麼、影響什麼。"),
    ("標點", "破折號", r"——|──|—", 2, "改用逗號、句號或括號；學術中文少用破折號。"),
    *[("大陸用語", word, rx, 0, f"臺灣用語建議改為「{tw}」。") for word, rx, tw in [
        ("質量", r"質量(?!守恆)", "品質"), ("視頻", r"視頻", "影片"), ("信息", r"信息", "資訊／訊息"),
        ("軟件", r"軟件", "軟體"), ("硬件", r"硬件", "硬體"), ("網絡", r"網絡", "網路"), ("用戶", r"用戶", "使用者"),
        ("默認", r"默認(?=設定|值|為|選項)", "預設"), ("水平", r"水平(?![線面軸])", "水準"),
        ("通過", r"通過(?=本研究|問卷|訪談|分析|調查|研究|觀察)", "透過"), ("渠道", r"渠道", "管道"),
        ("反饋", r"反饋", "回饋"), ("調研", r"調研", "調查研究"), ("高校", r"高校(?![長園務])", "大專校院"),
        ("課件", r"課件", "教材"), ("人工智能", r"人工智能", "人工智慧"), ("心理諮詢", r"心理(?:諮|咨)詢", "心理諮商"),
        ("賦能", r"賦能|抓手", "增能／具體寫出作法"), ("打印", r"打印", "列印"), ("屏幕", r"屏幕", "螢幕"),
        ("激活", r"激活", "啟動／激發"), ("支撐", r"數據支撐", "資料支持")]],
]


def load_sources(con) -> list[dict]:
    return db.all_dicts(con.execute("SELECT * FROM sources ORDER BY id"))


def load_blocks(con) -> list[dict]:
    """依章節順序的正文段落（含章節資訊）。"""
    return db.all_dicts(con.execute(
        "SELECT b.id,b.section_id,b.type,b.text,b.locked,c.number AS chapter,s.title AS section_title "
        "FROM blocks b JOIN sections s ON s.id=b.section_id JOIN chapters c ON c.id=s.chapter_id "
        "ORDER BY c.number,s.number,b.position,b.id"))


def plain(text: str) -> str:
    """去掉引用 token、輕量標記與空白後的字元。"""
    return re.sub(r"\s|\*", "", apa.TOKEN_RE.sub("", text))


def citations(text: str, sources: list[dict]) -> list[int]:
    """token 引用＋能對到文獻庫的手打引用（含重複）。"""
    known = {s["id"] for s in sources}
    return [i for i in apa.cited_ids(text) if i in known] + [
        m["source_id"] for m in grounding.manual_citations(text, sources) if m["source_id"] is not None]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.findall(text) if s.strip()]


def _excerpt(text: str, start: int, end: int) -> str:
    return re.sub(r"\[?@S[^\]]*\]?", "", text[max(0, start - 15):end + 15]).replace("\n", " ")


def ai_tone(blocks: list[dict], total_chars: int) -> dict:
    hits = []
    for category, phrase, rx, allow, suggestion in LEXICON:
        places = [{"section_id": b["section_id"], "block_id": b["id"],
                   "excerpt": _excerpt(b["text"], m.start(), m.end())}
                  for b in blocks for m in re.finditer(rx, b["text"])]
        if len(places) > allow:
            hits.append({"phrase": phrase, "category": category, "count": len(places),
                         "suggestion": suggestion, "places": places[:10]})
    hits.sort(key=lambda h: -h["count"])
    total = sum(h["count"] for h in hits)
    return {"total": total, "per_thousand": round(total / total_chars * 1000, 2) if total_chars else 0.0,
            "hits": hits}


def report(con) -> dict:
    sources = load_sources(con)
    blocks = [b for b in load_blocks(con) if b["type"] in PROSE and plain(b["text"])]
    chapters, used, n_citations = [], set(), 0
    for c in db.all_dicts(con.execute("SELECT * FROM chapters ORDER BY number")):
        mine = [b for b in blocks if b["chapter"] == c["number"]]
        cites = [citations(b["text"], sources) for b in mine]
        chars = sum(len(plain(b["text"])) for b in mine)
        cited = sum(bool(x) for x in cites)
        n = sum(len(x) for x in cites)
        used.update(i for x in cites for i in x)
        n_citations += n
        chapters.append({
            "id": c["id"], "number": c["number"], "title": c["title"], "chars": chars,
            "target": c["target_words"], "ratio": chars / c["target_words"] if c["target_words"] else 0,
            "paragraphs": len(mine), "cited_paragraphs": cited,
            "citation_coverage": cited / len(mine) if mine else 0, "citations": n})
    total = sum(c["chars"] for c in chapters)
    tone = ai_tone(blocks, total)
    all_sents = [(b, s) for b in blocks for s in sentences(apa.TOKEN_RE.sub("", b["text"]))]
    longs = sorted(({"section_id": b["section_id"], "block_id": b["id"], "length": len(plain(s)),
                     "excerpt": s[:40] + "…"} for b, s in all_sents if len(plain(s)) > LONG),
                   key=lambda x: -x["length"])

    target = sum(c["target"] for c in chapters) or 1
    done = sum(min(c["chars"], c["target"]) for c in chapters) / target
    need = [c for c in chapters if c["number"] != 4]
    paras, cited = sum(c["paragraphs"] for c in need), sum(c["cited_paragraphs"] for c in need)
    coverage = cited / paras if paras else 0
    breadth = len(used) / len(sources) if sources else 0
    volume = min(1, total / 3000)  # 字數太少時，用語與句子分數按比例打折
    long_ratio = len(longs) / len(all_sents) if all_sents else 0
    parts = [
        ("內容完成度", done * 30, 30, f"全文 {total} 字，相對各章目標共 {target} 字完成 {done:.0%}。"),
        ("引用覆蓋率", coverage * 25, 25, f"第四章以外的 {paras} 段中有 {cited} 段附引用。"),
        ("文獻使用廣度", breadth * 10, 10, f"文獻庫 {len(sources)} 筆中已引用 {len(used)} 筆。"),
        ("用語自然度", max(0, 20 - tone["per_thousand"] * 4) * volume, 20,
         f"每千字 {tone['per_thousand']} 處套語或大陸用語（每處每千字扣 4 分；未滿 3000 字按比例給分）。"),
        ("句子可讀性", max(0, 1 - long_ratio * 3) * 15 * volume, 15,
         f"{len(all_sents)} 句中有 {len(longs)} 句超過 {LONG} 字（未滿 3000 字按比例給分）。"),
    ]
    score_parts = [{"name": n, "score": round(s, 1), "max": m, "detail": d} for n, s, m, d in parts]
    return {
        "score": round(sum(p["score"] for p in score_parts)), "score_parts": score_parts,
        "chapters": chapters, "ai_tone": tone, "long_sentences": longs[:30],
        "totals": {"chars": total, "citations": n_citations, "sources_used": len(used),
                   "sources_total": len(sources)},
    }
