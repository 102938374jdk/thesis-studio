"""逐字稿去識別化：規則式偵測。寧可多標讓人工確認，但不把常見詞當姓名。"""
from __future__ import annotations

import re

NOTICE = ("自動遮罩僅依規則比對，不保證完整：暱稱、綽號、特殊事件、職稱與任教年資的組合等"
          "仍可能讓受訪者被辨識。儲存前請逐字人工檢查遮罩結果，並以自訂詞彙補遮。")

SURNAMES = ("陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴徐周葉蘇莊呂江何蕭羅高潘簡朱鍾游彭詹胡施沈余盧梁趙顏柯翁"
            "魏孫戴范方宋鄧杜傅侯曹薛丁卓阮馬董温溫唐藍石蔣古紀姚連馮歐程湯黎田康姜白汪鄒尤巫鐘涂龔嚴韓袁金童陸夏柳邵")
COMPOUND = ("歐陽", "張簡", "范姜", "司馬", "上官", "諸葛")
# 以姓氏字開頭、但其實是一般詞彙
COMMON = {
    "高興", "高中", "高職", "高年", "高度", "高層", "高分", "方法", "方面", "方向", "方式", "方案", "林務", "許多", "許可",
    "王道", "白天", "黃金", "曾經", "施行", "施測", "張力", "江湖", "馬上", "周圍", "周末", "周遭", "連續", "連結", "連絡",
    "程度", "程序", "藍色", "康復", "何況", "何必", "何種", "游泳", "金錢", "石頭", "田野", "溫度", "溫和", "溫暖",
    "古代", "童年", "嚴重", "嚴格", "唐突", "董事", "簡單", "簡直", "葉子", "胡亂", "潘", "余下", "梁柱", "汪洋",
    "張貼", "李子", "朱紅", "柳丁", "陸續", "夏天", "謝謝", "邵",
}
BIGRAM_BEFORE = {"謝謝", "感謝", "多謝", "課程", "過程", "工程", "對方", "地方", "各方", "雙方", "官方", "提高", "很高", "最高", "較高", "如何", "任何", "為何", "不曾", "未曾"}
TITLES = r"老師|同學|先生|小姐|太太|女士|主任|校長|組長|醫師|媽媽|爸爸"
# 名字部分不應出現的虛詞／代名詞
STOP = set("的我你他她它是和跟與在有也就都很了個位們這那叫讓被把給對向會要想說看聽找問各每某嗎呢啊吧喔不沒又再還才只")

_TITLE_RE = re.compile(TITLES)
_CUE_RE = re.compile(r"(?:我叫做?|我姓|名字(?:是|叫做?)|叫做|叫|姓名[:：]|受訪者[:：]|本人是?)\s*")
_NICK_SKIP = {"小學", "小組", "小孩", "小朋", "阿姨", "阿公", "阿嬤", "小班", "小型", "小的"}

_INST_SUFFIX = r"(?:科技大學|大學|高級中學|高中|高職|國中|國小|中學|小學|幼兒園|醫院|診所|基金會|公司|協會|補習班)"
# 機構名稱本體不含這些字（代名詞、動詞、虛詞），避免把「我們國中」「考上大學」當校名
_NAME_CHAR = r"(?:(?![我你他她們這那每所間個的在是到去教讀念就任職於從和與跟也有很多上考升進某甲乙丙丁了過當給讓對把說後前時])[\u4e00-\u9fff])"
_GENERIC = {"公立", "私立", "偏鄉", "一般", "普通", "明星", "大型", "中型", "小型", "完全", "國立", "市立", "縣立",
            "鄉下", "都市", "附近", "其他", "各級", "現代", "特殊", "實驗", "國民", "社區", "升學", "科技"}

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("電子郵件", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    ("身分證", re.compile(r"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?!\d)")),
    ("手機", re.compile(r"(?<![\d+])(?:\+886[- ]?9|09)\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)")),
    ("電話", re.compile(r"(?<![\d+])(?:\(0\d{1,2}\)|0[2-8]\d{0,2})[- ]?\d{3,4}[- ]?\d{3,4}(?:\s*(?:分機|#)\s*\d+)?(?!\d)")),
    ("地址", re.compile(
        r"(?:(?:(?![住在是家到我的於])[\u4e00-\u9fff]){2}[縣市])?"
        r"(?:(?:(?![住在是家到我的於])[\u4e00-\u9fff]){1,3}[鄉鎮市區])?"
        r"(?:(?![住在是家到我的於])[\u4e00-\u9fff]){1,6}(?:路|街|大道)"
        r"(?:[一二三四五六七八九十\d]+段)?(?:\d+巷)?(?:\d+弄)?\d+(?:之\d+)?號(?:\d+樓(?:之\d+)?)?")),
    ("日期", re.compile(
        r"(?:民國\s*)?(?<!\d)\d{2,4}\s*[年/.-]\s*(?:1[0-2]|0?[1-9])\s*[月/.-]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d)日?"
        r"|民國\s*\d{2,3}\s*年(?:\s*\d{1,2}\s*月)?|(?<!\d)\d{4}\s*年\s*\d{1,2}\s*月|(?<!\d)\d{1,2}\s*月\s*\d{1,2}\s*[日號]")),
]
_INST_RE = re.compile(rf"({_NAME_CHAR}{{2,10}}?){_INST_SUFFIX}")


def _is_name(text: str, start: int, cand: str) -> bool:
    comp = cand[:2] in COMPOUND
    if not (comp or cand[0] in SURNAMES):
        return False
    given = cand[2 if comp else 1:]
    if len(given) > 2 or any(c in STOP for c in given):
        return False
    if cand[:2] in COMMON or (not given and cand in COMMON):
        return False
    return not (start and text[start - 1] + cand[0] in BIGRAM_BEFORE)


def _names(text: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for m in _TITLE_RE.finditer(text):
        t = m.start()
        for n in (4, 3, 2, 1):  # 由長到短
            s = t - n
            if s < 0:
                continue
            cand = text[s:t]
            if not re.fullmatch(r"[\u4e00-\u9fff]+", cand) or (n == 4 and cand[:2] not in COMPOUND):
                continue
            if _is_name(text, s, cand):
                if cand == "連" and text[m.end():m.end() + 1] in ("都", "也"):  # 「連老師都…」
                    continue
                out.append((s, t))
                break
    for m in _CUE_RE.finditer(text):
        s = m.end()
        run = re.match(r"[\u4e00-\u9fff]{0,4}", text[s:])[0]
        title = _TITLE_RE.search(run)
        if title:
            continue  # 已由稱謂規則處理
        if m[0].strip() == "我姓" and run[:1] in SURNAMES:
            out.append((s, s + (2 if run[:2] in COMPOUND else 1)))
            continue
        limit = 4 if run[:2] in COMPOUND else 3
        cand = run[:limit]
        while cand and cand[-1] in STOP:
            cand = cand[:-1]
        if len(cand) >= 2 and _is_name(text, s, cand):
            out.append((s, s + len(cand)))
    for m in re.finditer(r"([阿小][\u4e00-\u9fff])(?=同學|老師|媽媽|爸爸)", text):
        if m[1] not in _NICK_SKIP and m[1][1] not in STOP:
            out.append(m.span(1))
    # 完整姓名出現過一次，其他位置（沒有稱謂）也要遮
    for name in {text[s:e] for s, e in out if e - s >= 2}:
        out += [m.span() for m in re.finditer(re.escape(name), text)]
    return out


def preview(text: str, custom_terms: list[dict] | None = None) -> dict:
    raw: list[tuple[int, int, str, str, int]] = []  # start,end,type,指定替換,優先序
    for c in custom_terms or []:
        term = c.get("term") or ""
        if term:
            raw += [(m.start(), m.end(), "自訂", c.get("replacement") or "", 0)
                    for m in re.finditer(re.escape(term), text)]
    for i, (typ, rx) in enumerate(PATTERNS, 1):
        raw += [(m.start(), m.end(), typ, "", i) for m in rx.finditer(text)]
    for m in _INST_RE.finditer(text):
        if m[1][-2:] not in _GENERIC:
            raw.append((m.start(), m.end(), "學校機構", "", 20))
    raw += [(s, e, "姓名", "", 30) for s, e in _names(text)]

    merged: list[list] = []
    for s, e, typ, rep, pri in sorted(raw, key=lambda x: (x[0], -x[1], x[4])):
        if merged and s < merged[-1][1]:
            g = merged[-1]
            g[1] = max(g[1], e)
            if pri < g[4]:
                g[2:5] = [typ, rep, pri]
        else:
            merged.append([s, e, typ, rep, pri])

    labels: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}
    hits, parts, pos = [], [], 0
    for s, e, typ, rep, _ in merged:
        word = text[s:e]
        if not rep:
            if (typ, word) not in labels:
                counts[typ] = counts.get(typ, 0) + 1
                labels[(typ, word)] = f"〔{typ}{counts[typ]}〕"
            rep = labels[(typ, word)]
        hits.append({"start": s, "end": e, "text": word, "type": typ, "replacement": rep})
        parts += [text[pos:s], rep]
        pos = e
    parts.append(text[pos:])
    return {"masked": "".join(parts), "hits": hits, "notice": NOTICE}
