"""研究會用到的紙本文件範本。只套使用者填的資料；沒填的留底線，不編造內容。"""
from __future__ import annotations

import io

BLANK = "＿＿＿＿＿＿"
FIELDS = [("topic", "論文題目"), ("purpose", "研究目的（一兩句話）"), ("school", "學校系所"), ("author", "研究生姓名"), ("advisor", "指導教授"),
          ("contact", "聯絡方式"), ("subjects", "研究對象"), ("minutes", "一次大約幾分鐘"), ("keep", "資料保存到何時")]
DOCS = {
    "consent_interview": ("訪談同意書", "受訪者簽名用。含錄音、匿名、隨時可退出。"),
    "consent_survey": ("問卷說明與同意", "放在問卷最前面，填答前先看。"),
    "consent_parent": ("家長同意書", "研究對象未滿 18 歲時，請家長或監護人簽名。"),
    "letter_expert": ("專家審查邀請函", "請專家學者幫忙看問卷題目。搭配審查表寄出。"),
    "letter_school": ("研究協助函", "請學校或機構同意讓你發問卷、進班或訪談。"),
    "sheet_participant": ("受訪者基本資料表", "訪談前請對方填。"),
    "sheet_interview": ("訪談札記表", "每次訪談完當天寫，記下現場狀況和自己的想法。"),
    "sheet_observation": ("觀察紀錄表", "進班或到現場觀察時用，把看到的和自己的解讀分開寫。"),
    "sheet_reflection": ("教學省思札記表", "行動研究或教學實驗，每次上完課寫。"),
    "sheet_check": ("受訪者檢核表", "把整理好的逐字稿或結果給受訪者確認。"),
    "schedule": ("研究進度表", "計畫口試常要附的甘特圖格式，自己塗滿格子。"),
}


def build(kind: str, info: dict[str, str]) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    from .instruments import _font, _table

    v = {k: (info.get(k) or "").strip() or BLANK for k, _ in FIELDS}
    doc = Document()
    for name in ("Normal", "Heading 1", "Heading 2"):
        _font(doc.styles[name])
    doc.styles["Normal"].font.size = Pt(12)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    doc.add_heading(DOCS[kind][0], 1).alignment = WD_ALIGN_PARAGRAPH.CENTER

    def p(*lines: str) -> None:
        for line in lines:
            doc.add_paragraph(line)

    def grid(head: list[str], rows: list[list[str]], widths: list[float], height: float = 0) -> None:
        t = _table(doc, head, rows, widths)
        for row in t.rows[1:] if height else []:
            row.height = Cm(height)
        doc.add_paragraph()

    def sign(*who: str) -> None:
        p("", *[f"{w}簽名：＿＿＿＿＿＿＿＿　　日期：＿＿＿年＿＿月＿＿日" for w in who])

    me = [f"研究生：{v['author']}（{v['school']}）", f"指導教授：{v['advisor']}", f"聯絡方式：{v['contact']}"]
    intro = f"我是{v['school']}的研究生{v['author']}，正在進行論文「{v['topic']}」。研究目的：{v['purpose'].rstrip('。')}。"

    if kind == "consent_interview":
        p("您好：", intro + "誠摯邀請您接受訪談。請先閱讀以下說明，有任何疑問都可以直接詢問。")
        p(f"一、進行方式：訪談一次約 {v['minutes']} 分鐘，談話內容與研究主題有關。必要時會再與您約時間補充。",
          "二、錄音：經您同意後全程錄音，只用來整理逐字稿。您可以隨時要求暫停或關閉錄音。",
          "三、保密：論文中以代號稱呼您，並刪除可辨識您或所屬單位的資訊。",
          f"四、資料保存：錄音與文字檔由研究者加密保管，保存至{v['keep']}後銷毀。",
          "五、自願參與：您可以不回答任何問題，也可以隨時退出，不需要理由，也不會有任何不利影響。",
          "六、確認內容：逐字稿整理後會請您過目，您可以更正或刪除不願公開的部分。",
          "七、可能的風險與好處：＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿（請研究者依實際情形填寫）")
        p("□ 我已了解以上說明，同意接受訪談。", "□ 我同意錄音。　□ 我不同意錄音，僅可做筆記。", "本同意書一式兩份，雙方各留一份。")
        sign("受訪者", "研究者")
        p(*me)
    elif kind == "consent_survey":
        p("您好：", intro)
        p(f"這份問卷約需 {v['minutes']} 分鐘。問卷不記名，答案沒有對錯，請依實際情形作答。資料只做整體統計分析，不會公開個別答案。",
          "您可以自由決定是否填寫，也可以中途停止，不會有任何不利影響。", f"資料由研究者保管至{v['keep']}後銷毀。",
          "□ 我已閱讀說明，同意填寫這份問卷。", "敬祝　平安順心")
        p(*me)
    elif kind == "consent_parent":
        p("親愛的家長您好：", intro + "希望邀請您的孩子參與。")
        p(f"一、參與內容：{BLANK}{BLANK}（請填：填問卷／參與課程／接受訪談／被觀察），約 {v['minutes']} 分鐘。",
          "二、是否錄音、錄影或拍照：□ 否　□ 是，用途為：＿＿＿＿＿＿＿＿＿＿",
          "三、保密：論文中不會出現孩子的姓名、班級、學校或可辨識的影像。",
          "四、自願參與：不參加或中途退出，都不會影響孩子的成績、權益或與學校的關係。",
          "五、孩子本人也會被詢問意願；孩子不願意時，研究者會尊重孩子的決定。",
          f"六、資料由研究者保管至{v['keep']}後銷毀。")
        p("□ 同意　□ 不同意　　我的孩子＿＿＿＿＿＿（班級＿＿＿＿　座號＿＿）參與這項研究。")
        sign("家長或監護人", "學生")
        p(*me)
    elif kind == "letter_expert":
        p("敬愛的＿＿＿＿＿＿教授／老師，您好：", intro, f"本研究以{v['subjects']}為對象，自編問卷初稿已完成。素仰您在此領域的專業，懇請撥冗協助審查題目，讓問卷更周延。",
          "隨信附上審查表，請就每一題與所屬面向的相關程度評分（1 至 4 分），並在意見欄寫下修改建議。",
          "懇請於＿＿月＿＿日前擲回。如有任何疑問，歡迎隨時聯絡。", "由衷感謝您的指導與協助。敬頌　教安")
        p(*me)
        doc.add_heading("審查委員資料", 2)
        grid(["項目", "內容"], [["姓名", ""], ["服務單位與職稱", ""], ["專長領域", ""], ["是否同意在論文附錄列名", "□ 同意　□ 不同意"]], [6, 10])
    elif kind == "letter_school":
        p("＿＿＿＿＿＿＿＿（學校／機構）校長／主管鈞鑒：", intro + f"擬以{v['subjects']}為研究對象，懇請貴單位惠予協助。")
        p("一、需要協助的事項：□ 發放問卷　□ 進班觀察　□ 訪談　□ 實施教學課程　□ 其他：＿＿＿＿＿＿", f"二、預計時間：＿＿年＿＿月至＿＿年＿＿月，每次約 {v['minutes']} 分鐘。",
          "三、研究倫理：參與者均為自願並簽署同意書；未滿 18 歲者另取得家長同意。論文不揭露貴單位名稱與個人身分。",
          "四、研究完成後，願意提供研究結果供貴單位參考。", "懇請惠允，不勝感激。")
        p(*me)
        p("", "□ 同意協助　□ 不克協助　　單位核章：＿＿＿＿＿＿＿＿　　日期：＿＿＿＿＿＿")
    elif kind == "sheet_participant":
        p("以下資料只用來說明研究對象的背景，論文中會以代號呈現。不方便填的可以空白。")
        grid(["項目", "內容"], [[x, ""] for x in ("代號（研究者填）", "性別", "年齡或年齡層", "最高學歷", "職稱或身分", "年資", "與研究主題有關的經驗", "方便聯絡的時間")], [6, 10.4], 1.1)
    elif kind == "sheet_interview":
        grid(["項目", "內容"], [[x, ""] for x in ("受訪者代號", "日期與起訖時間", "地點與環境", "錄音檔名")], [5, 11.4], .9)
        grid(["記錄重點", "內容"], [[x, ""] for x in ("受訪者的神情、語氣、停頓", "印象最深的一句話", "這次出現的新想法", "和之前受訪者相同或不同的地方", "下次要追問什麼", "我自己的反應與可能的偏見")], [5, 11.4], 2.4)
    elif kind == "sheet_observation":
        grid(["項目", "內容"], [[x, ""] for x in ("日期與起訖時間", "地點與場合", "在場的人（用代號）", "觀察重點")], [5, 11.4], .9)
        grid(["時間", "看到、聽到的（只寫事實）", "我的解讀與疑問"], [["", "", ""] for _ in range(7)], [2.2, 8.4, 5.8], 2.2)
    elif kind == "sheet_reflection":
        grid(["項目", "內容"], [[x, ""] for x in ("日期與節次", "單元或活動名稱", "班級（用代號）")], [5, 11.4], .9)
        grid(["省思重點", "內容"], [[x, ""] for x in ("今天原本想達成什麼", "實際發生了什麼", "學生的反應（舉一個具體例子）", "哪裡順利，為什麼", "哪裡卡住，為什麼", "下次要怎麼改")], [5, 11.4], 2.6)
    elif kind == "sheet_check":
        p("您好：感謝您接受訪談。附上整理後的內容，請確認是否符合您的意思。")
        grid(["確認項目", "結果"], [["內容符合我的原意", "□ 符合　□ 大致符合　□ 需要修改"], ["需要更正的地方（請寫頁碼或段落）", ""], ["不希望公開的地方", ""], ["想再補充的話", ""]], [6.4, 10], 1.8)
        sign("受訪者")
        p(*me)
    else:
        p(f"論文題目：{v['topic']}")
        tasks = ("確定題目", "蒐集與整理文獻", "撰寫研究計畫", "計畫口試", "編製問卷或訪談大綱", "專家審查與預試", "正式蒐集資料", "整理與分析資料", "撰寫結果與討論", "修改全文", "學位口試", "修正與繳交")
        grid(["工作項目", *[f"{i}月" for i in range(1, 13)]], [[t, *[""] * 12] for t in tasks], [4.6, *[1.0] * 12], .9)
        p("說明：月份可依實際起始時間修改，並在預定進行的月份塗滿格子。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
