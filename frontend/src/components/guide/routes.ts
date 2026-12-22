/** 研究類型與步驟。id 必須和後端 core/projects.py 的 OUTLINES 一致（routes.test.ts 會檢查）。 */
export interface Step { t: string; d: string; to?: [label: string, path: string][] }
export interface Route { id: string; name: string; eg: string; collect: Step[]; analyze: Step[] }

const ask = (label: string, kind: string): [string, string] => [label, `quant?ask=${kind}`]
const docs = (label = "下載表格與同意書"): [string, string] => [label, "instruments?tab=docs"]
const data: [string, string] = ["上傳資料", "quant"]
const clean: Step = { t: "上傳資料，先檢查一遍", d: "用 Excel 或 CSV 上傳，一列一筆、一欄一個項目。先看有沒有漏填或打錯。", to: [data, ask("檢查資料", "data_check")] }
const ethics: Step = { t: "確認要不要送倫理審查", d: "研究對象是人的時候，先問指導教授或學校規定，通過後才能開始收資料。", to: [docs()] }
const code: Step = { t: "標編碼、整理成主題", d: "匯入文字後反白標籤，再把像的歸成一類。", to: [["開始編碼", "qual?tab=code"], ["找文字", "qual?tab=search"]] }
const trust: Step = { t: "檢查可不可信", d: "請另一個人標幾份，看兩人像不像；也看不同資料說的是否一致。", to: [["可信度檢查", "qual?tab=check"], ["研究手札", "qual?tab=memos"]] }
const tables: Step = { t: "做成表放進論文", d: "按「存起來」後，寫作頁就能插入。", to: [["質性表格", "qual?tab=tables"]] }

export const BEFORE: Step[] = [
  { t: "找文獻，看別人做過什麼", d: "把讀過的文獻加進來，再看哪裡還沒人做。", to: [["文獻庫", "library"], ["缺口雷達", "gaps"]] },
  { t: "寫下研究問題", d: "一句話說清楚你想知道什麼，後面每一步都對著它做。", to: [["去寫作", "writing"]] },
]
export const AFTER: Step[] = [
  { t: "寫成論文", d: "整份連在一起改，分析表可以直接插入。", to: [["去寫作", "writing"]] },
  { t: "檢查引用、匯出 Word", d: "確認文中引用和參考文獻對得上，再匯出。", to: [["引用檢查與匯出", "citations"]] },
  { t: "練習口試", d: "先看看可能被問什麼。", to: [["口試模擬", "reviews"]] },
]

export const ROUTES: { group: string; items: Route[] }[] = [
  { group: "還不確定", items: [
    { id: "mixed", name: "還不確定，或問卷加訪談", eg: "數字和說法都要，互相對照",
      collect: [{ t: "準備問卷和訪談大綱", d: "先請專家看過題目，再找少數人試填。", to: [["設計工具", "instruments"], docs()] }, ethics],
      analyze: [{ ...clean, t: "先看問卷的數字" }, { t: "再看訪談的內容", d: "匯入逐字稿、標編碼、整理成主題。", to: [["質性分析", "qual"]] },
        { t: "把兩邊放在一起看", d: "一致的地方、互相矛盾的地方，都要寫出來。", to: [["混合方法", "mixed"]] }] },
  ] },
  { group: "做實驗", items: [
    { id: "experiment", name: "教學或活動實驗", eg: "一班用新方法、一班照舊，比較有沒有效",
      collect: [{ t: "決定怎麼比、要多少人", d: "有沒有對照組、測幾次，會決定後面用什麼方法分析。", to: [ask("算人數", "power"), ask("隨機分組", "randomize")] },
        ethics, { t: "前測 → 上課 → 後測", d: "兩組除了教法以外盡量一樣，每次上課都做紀錄。", to: [docs("下載紀錄表")] }],
      analyze: [clean, { t: "比較有沒有效", d: "有前測和後測、分兩組，用第一個；測三次以上，用第二個。", to: [ask("兩組前後測", "ancova"), ask("兩組測好幾次", "mixed_anova"), ask("只有一組前後測", "paired_t")] }] },
    { id: "lab", name: "實驗室或理工實驗", eg: "改變溫度、配方、參數，量測結果",
      collect: [{ t: "列出要改變的條件和要量的東西", d: "其他條件固定不變；每種條件至少重複三次。", to: [ask("排隨機順序", "randomize"), ask("算重複次數", "power")] },
        { t: "校正儀器，邊做邊記", d: "儀器型號、批號、環境條件和異常都要當下寫。", to: [ask("畫校正曲線", "curve_fit"), docs("下載實驗紀錄表")] }],
      analyze: [clean, { t: "看條件有沒有影響", d: "同時改變兩種以上的條件，要一起分析。", to: [ask("一種條件", "anova"), ask("兩到四種條件", "factorial_anova")] },
        { t: "找出曲線，或比較兩種量測方法", d: "例如反應速率、劑量反應，或新舊儀器量得像不像。", to: [ask("擬合曲線", "curve_fit"), ask("兩種量法比一比", "method_agreement")] }] },
    { id: "clinical", name: "醫護、運動或健康研究", eg: "治療有沒有效、追蹤多久會發生、篩檢準不準",
      collect: [{ t: "先送倫理審查", d: "涉及病人、檢體或介入的研究，通過後才能收案；有些還要先登錄試驗。", to: [docs()] },
        { t: "算人數、隨機分組", d: "分組名單先排好，記下亂數種子，別人才能重現。", to: [ask("算人數", "power"), ask("隨機分組", "randomize")] },
        { t: "依計畫收案和追蹤", d: "中途退出的人數和原因都要留下來。", to: [docs("下載紀錄表")] }],
      analyze: [clean, { t: "依你的問題選分析", d: "看你想知道的是哪一種。", to: [ask("多久會發生", "survival"), ask("篩檢準不準", "roc"), ask("會不會發生", "logistic"), ask("發生幾次", "count_regression"), ask("兩種一樣好嗎", "equivalence"), ask("前後有或沒有", "paired_proportion")] }] },
    { id: "single_case", name: "單一受試實驗", eg: "特教、諮商、復健：少數幾個人，反覆測很多次",
      collect: [{ t: "選定要改變的行為，寫清楚怎麼算一次", d: "請另一個人同時記錄，之後要算兩人一不一致。", to: [docs("下載紀錄表"), ask("兩人記錄一致嗎", "rater_agreement")] },
        { t: "先記錄平常的樣子，穩定後再介入", d: "每個階段通常至少記 3 到 5 次，常用「平常—介入—平常—介入」。", to: [docs("下載同意書")] }],
      analyze: [clean, { t: "看圖和重疊的程度", d: "主要看折線圖的變化，數字用來輔助。", to: [ask("介入前後比較", "single_case")] }] },
    { id: "system", name: "開發系統、教材或產品", eg: "做一個 App、教具或課程，看好不好用",
      collect: [{ t: "先問使用者需要什麼", d: "訪談或小問卷都可以，結果就是你的設計依據。", to: [["設計工具", "instruments"]] },
        { t: "做出來，請專家和使用者試用", d: "給他們幾個任務，記錄有沒有完成、花多久、卡在哪。", to: [docs("下載試用紀錄表"), ask("專家看法一致嗎", "delphi")] }],
      analyze: [clean, { t: "看好不好用、有沒有效", d: "用 10 題的易用性量表，再比較使用前後。", to: [ask("算易用性分數", "sus"), ask("使用前後比較", "paired_t")] },
        { t: "整理使用者的意見", d: "把意見當成逐字稿匯入、標編碼。", to: [["質性分析", "qual"]] }] },
  ] },
  { group: "調查與觀察", items: [
    { id: "survey", name: "發問卷", eg: "看現況、比背景、找關係",
      collect: [{ t: "編問卷、請專家看題目", d: "先找少數人試填，把不好的題目挑掉。", to: [["設計問卷", "instruments"], ask("題目好不好", "item_analysis"), ask("問卷可靠嗎", "reliability")] },
        { t: "決定發幾份，正式發放", d: "先算人數，並多發一些，因為會有無效問卷。", to: [ask("算人數", "power"), docs("下載問卷說明")] }],
      analyze: [clean, { t: "回答你的研究問題", d: "通常照這個順序寫第四章。", to: [ask("現況如何", "descriptives"), ask("不同背景有沒有差", "group_differences"), ask("有沒有關係", "correlation"), ask("什麼影響結果", "regression"), ask("整張關係圖", "sem")] }] },
    { id: "qualitative", name: "訪談、觀察或個案研究", eg: "深入了解少數人的經驗或一個場域",
      collect: [{ t: "寫訪談大綱、找人", d: "選真的有這種經驗的人，訪到沒有新東西出現為止。", to: [["寫大綱", "instruments"], docs()] }, ethics,
        { t: "訪談，當天寫札記", d: "錄音轉成文字後匯入，記得改用代號。", to: [["匯入逐字稿", "qual"]] }],
      analyze: [code, trust, tables] },
    { id: "action", name: "行動研究", eg: "老師改進自己的教學，做一輪改一輪",
      collect: [{ t: "說清楚想改善什麼", d: "寫下現在的問題，和你打算怎麼做。", to: [["去寫作", "writing"]] },
        { t: "計畫 → 行動 → 觀察 → 省思，再來一輪", d: "每一輪都留下紀錄，第二輪要說明改了什麼。", to: [docs("下載省思與觀察表")] }],
      analyze: [code, { t: "看學生有沒有進步", d: "有前後測成績就比一比，和觀察紀錄互相對照。", to: [ask("前後比較", "paired_t"), ["混合方法", "mixed"]] }, trust, tables] },
  ] },
  { group: "用現成的資料", items: [
    { id: "secondary", name: "現成的統計資料", eg: "政府開放資料、資料庫、歷年數字",
      collect: [{ t: "確認資料來源和使用規定", d: "寫下誰收集的、哪一年、有多少人、哪些不能用。", to: [["記在文獻庫", "library"]] }],
      analyze: [clean, { t: "整理成要用的樣子", d: "合併選項、排除不符合的資料，每一步都要寫進論文。", to: [data] },
        { t: "依你的問題選分析", d: "看你想知道的是哪一種。", to: [ask("政策前後有沒有變", "interrupted_ts"), ask("什麼影響結果", "regression"), ask("發生幾次", "count_regression"), ask("不同學校或地區", "multilevel"), ask("分成幾種類型", "cluster")] }] },
    { id: "text", name: "分析文本、作品或史料", eg: "課本、新聞、法規、文學作品、檔案",
      collect: [{ t: "決定看哪些、怎麼挑", d: "寫清楚範圍、年代和挑選的理由，別人才能照著找。", to: [docs("下載文本紀錄表")] },
        { t: "把文字匯進來", d: "類型選「文件」，一份一筆，並記下出處。", to: [["匯入文字", "qual"]] }],
      analyze: [code, { t: "數一數各類出現幾次", d: "要比較不同來源時，把次數做成表再分析。", to: [["質性表格", "qual?tab=tables"], ask("兩種分類有沒有關係", "chi_square")] }, trust] },
    { id: "review", name: "整理別人的研究", eg: "系統性回顧、把很多篇結果合起來算",
      collect: [{ t: "先寫好要找什麼、怎麼挑", d: "用哪些資料庫、關鍵字、年份、哪些不收，要在開始找之前決定。", to: [docs("下載篩選流程表")] },
        { t: "找文獻、一篇一篇篩", d: "每一關剩幾篇、為什麼刪都要記。最好兩個人各自篩。", to: [["文獻庫", "library"], ask("兩人篩選一致嗎", "rater_agreement")] },
        { t: "把每篇的重點抄成一張表", d: "人數、方法、結果，格式要一致。", to: [docs("下載摘錄表")] }],
      analyze: [{ t: "把結果合起來", d: "每篇都有數字時可以合併計算；沒有就用文字整理。", to: [data, ask("合併很多篇", "meta_analysis"), ["知識圖譜", "graph"]] }] },
    { id: "expert", name: "請專家給意見", eg: "找出重要指標、排出優先順序",
      collect: [{ t: "列出指標，邀請專家", d: "從文獻整理初稿，常見找 10 到 15 位，並說明挑選理由。", to: [docs("下載專家邀請函"), ["設計問卷", "instruments"]] },
        { t: "發第一輪，整理後再發下一輪", d: "把上一輪的結果附給專家看，直到意見穩定，通常 2 到 3 輪。", to: [data] }],
      analyze: [{ t: "看意見一不一致", d: "每一輪都算一次。", to: [ask("專家有共識嗎", "delphi")] },
        { t: "算出哪個最重要", d: "請專家兩兩比較後，算出每個指標的比重。", to: [ask("排出優先順序", "ahp")] }] },
  ] },
]

export const ALL = ROUTES.flatMap((g) => g.items)
export const stepsOf = (r: Route) => [
  { group: "開始前", items: BEFORE }, { group: "收集資料", items: r.collect }, { group: "分析", items: r.analyze }, { group: "完成論文", items: AFTER },
]
