export interface Coding { id: number; code_id: number; start: number; end: number; quote: string; memo: string; code_name: string; color: string }
export interface Code { id: number; parent_id: number | null; name: string; level: string; description: string; color: string; count: number; include: string; exclude: string; role: string }
export interface TranscriptRow { id: number; title: string; participant: string; length: number; coding_count: number; attributes: Attributes }
export interface Transcript { id: number; title: string; participant: string; text: string; codings: Coding[]; attributes: Attributes }

/** kind、date、place、minutes 為固定欄位，其餘是自訂的受訪者背景 */
export type Attributes = Record<string, string>
export const SOURCES: Record<string, string> = { interview: "訪談", focus: "焦點團體", observation: "觀察紀錄", document: "文件", reflection: "省思札記", open: "開放式問卷" }
export const ROLES: Record<string, string> = { causal: "因果條件（為什麼會發生）", phenomenon: "核心現象（主要在講什麼）", context: "脈絡條件（在什麼情境下）", intervening: "中介條件（什麼讓它變強或變弱）", strategy: "行動策略（當事人怎麼應對）", consequence: "結果（後來怎樣）" }

export const LEVELS: Record<string, string> = { open: "開放", axial: "主軸", selective: "選擇性" }
/** 新編碼的預設顏色（會存進資料庫） */
export const PALETTE = ["#0f766e", "#1d4ed8", "#7c3aed", "#be185d", "#b45309", "#4d7c0f", "#0e7490", "#9f1239"]

/** 後端 offset 以 Unicode code point 計；JS 字串以 UTF-16 計 */
export const toCodePoint = (text: string, utf16: number) => Array.from(text.slice(0, utf16)).length

/** 樹狀攤平（含深度） */
export function flatten(codes: Code[]) {
  const out: { code: Code; depth: number }[] = []
  const walk = (parent: number | null, depth: number) => codes.filter((c) => c.parent_id === parent).forEach((code) => {
    out.push({ code, depth })
    walk(code.id, depth + 1)
  })
  walk(null, 0)
  return out
}
export const descendants = (codes: Code[], id: number): number[] =>
  [id, ...codes.filter((c) => c.parent_id === id).flatMap((c) => descendants(codes, c.id))]
export const indent = (depth: number) => "　".repeat(depth)
