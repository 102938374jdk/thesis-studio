/** 白話問題 → 分析方法。ask 內的欄位用白話文字顯示，其餘選填欄位收在「更多設定」。 */
export interface Question { q: string; eg: string; kind: string; ask: Record<string, { label: string; help?: string }>; tip?: string }

const G = (label: string, help?: string) => ({ label, help })

export const QUESTIONS: { group: string; items: Question[] }[] = [
  { group: "開始前", items: [
    { q: "我要找多少人填？", eg: "例：比較兩班，每班至少要幾人", kind: "power",
      ask: { test: G("你打算怎麼比？"), effect: G("預期差別有多大？", "不確定就填中等。比兩組或前後測：小 0.2、中 0.5、大 0.8；比三組以上：小 0.1、中 0.25、大 0.4；看相關：小 0.1、中 0.3、大 0.5；迴歸：小 0.02、中 0.15、大 0.35。") } },
  ] },
  { group: "先看資料", items: [
    { q: "填答的是哪些人？", eg: "例：男女各幾人、各年級佔幾成", kind: "frequencies", ask: { columns: G("要數哪些？", "選性別、年級、年資這類分類的欄位。") } },
    { q: "大家的分數大概多高？", eg: "例：學生的幸福感平均幾分", kind: "descriptives", ask: { columns: G("要看哪些分數？"), group: G("要分開看嗎？", "例如選「性別」，男女會分開算。") } },
    { q: "我的問卷可靠嗎？", eg: "例：這 10 題是不是在問同一件事", kind: "reliability", ask: { columns: G("勾選同一份量表的題目", "反向題要先到「資料集」轉換，再選名稱結尾是 _r 的那一欄。") } },
    { q: "題目可以分成哪幾類？", eg: "例：自編問卷，還不知道有幾個面向", kind: "efa", ask: { columns: G("勾選要分類的題目") } },
    { q: "題目有照我設計的分類嗎？", eg: "例：原本設計 3 個面向，想確認對不對", kind: "cfa", ask: { factors: G("每個面向有哪些題目？", "一個面向一組，先改名稱再勾題目。") } },
  ] },
  { group: "比一比有沒有差", items: [
    { q: "同一群人，前後有沒有變？", eg: "例：上課前測和上課後測", kind: "paired_t", ask: { pre: G("前面那次的分數"), post: G("後面那次的分數") } },
    { q: "一班用新方法、一班照舊，有沒有比較好？", eg: "例：實驗組與對照組，都有前測和後測", kind: "ancova",
      tip: "兩班原本程度可能不同，這個方法會先把起跑點拉平再比。",
      ask: { dv: G("後測分數"), group: G("哪一欄記錄是哪一班／哪一組？"), covariate: G("前測分數", "沒有前測的話，可用實驗前的段考成績。") } },
    { q: "兩種人有沒有差？", eg: "例：男生和女生的學習態度", kind: "independent_t",
      ask: { dv: G("要比的分數"), group: G("用什麼分成兩種人？"), group_a: G("第一種人", "分類剛好兩種就不用填。"), group_b: G("第二種人", "分類剛好兩種就不用填。") } },
    { q: "三種以上的人有沒有差？", eg: "例：七、八、九年級的幸福感", kind: "anova", ask: { dv: G("要比的分數"), group: G("用什麼來分組？") } },
    { q: "兩種分類有沒有關係？", eg: "例：性別和有沒有補習", kind: "chi_square", tip: "兩欄都是分類、不是分數時用這個。", ask: { row: G("第一種分類"), col: G("第二種分類") } },
  ] },
  { group: "找關係", items: [
    { q: "兩件事會不會一起變高或變低？", eg: "例：幸福感高的人，學習態度也比較好嗎", kind: "correlation", ask: { columns: G("要看哪些分數？", "至少選兩個。") } },
    { q: "哪些因素能預測結果？", eg: "例：哪些因素最能預測工作倦怠", kind: "regression", ask: { dv: G("你想預測的結果"), predictors: G("可能有影響的因素", "選總分或平均分數。") } },
    { q: "A 是不是透過 B 影響 C？", eg: "例：校長領導 → 教師心理資本 → 學校效能", kind: "mediation", ask: { x: G("A：起點"), m: G("B：中間的關卡"), y: G("C：最後的結果") } },
    { q: "這個關係會不會因人而異？", eg: "例：壓力對倦怠的影響，支持多的人比較小嗎", kind: "moderation", ask: { x: G("原因"), w: G("可能讓關係變強或變弱的條件"), y: G("結果") } },
    { q: "不同學校或班級差很多怎麼辦？", eg: "例：學生來自 20 所學校", kind: "multilevel", ask: { dv: G("要看的分數"), cluster: G("哪一欄記錄學校或班級？"), predictors: G("可能有影響的因素") } },
  ] },
]
