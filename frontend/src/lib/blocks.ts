/** 段落文字（輕量標記＋引用 token）⇄ TipTap JSON。後端只存文字，前後端以此為唯一轉換點。 */
import type { Block, Source } from "./types"

export interface PMNode { type: string; attrs?: Record<string, any>; content?: PMNode[]; text?: string; marks?: { type: string }[] }
export const TOKEN = /\[@S\d+(?::[^;\]|]+)?(?:\s*;\s*@S\d+(?::[^;\]|]+)?)*(?:\|n)?\]/
const SPLIT = new RegExp(`(${TOKEN.source}|\\*\\*.+?\\*\\*|\\*[^*\\n]+?\\*|\\n)`)

export function parseInline(text: string, marks: { type: string }[] = []): PMNode[] {
  return text.split(SPLIT).filter(Boolean).flatMap((p): PMNode[] => {
    if (p === "\n") return [{ type: "hardBreak" }]
    if (new RegExp(`^${TOKEN.source}$`).test(p)) return [{ type: "cite", attrs: { token: p } }]
    if (p.startsWith("**") && p.endsWith("**") && p.length > 4) return parseInline(p.slice(2, -2), [...marks, { type: "bold" }])
    if (p.startsWith("*") && p.endsWith("*") && p.length > 2 && !p.startsWith("**")) return parseInline(p.slice(1, -1), [...marks, { type: "italic" }])
    return [{ type: "text", text: p, ...(marks.length ? { marks } : {}) }]
  })
}

export function inlineText(nodes: PMNode[] = []): string {
  return nodes.map((n) => {
    if (n.type === "hardBreak") return "\n"
    if (n.type === "cite") return n.attrs!.token as string
    let t = n.text ?? ""
    const has = (m: string) => n.marks?.some((x) => x.type === m)
    if (!t.trim()) return t
    if (has("italic")) t = `*${t}*`
    if (has("bold")) t = `**${t}**`
    return t
  }).join("")
}

const para = (text: string): PMNode => ({ type: "paragraph", content: parseInline(text) })

export function toDoc(blocks: Block[]): PMNode {
  const content = blocks.map((b): PMNode => {
    const attrs = { blockId: b.id, locked: !!b.locked, origin: b.origin }
    switch (b.type) {
      case "heading": return { type: "heading", attrs: { ...attrs, level: 3 }, content: parseInline(b.text) }
      case "quote": return { type: "blockquote", attrs, content: b.text.split("\n").map(para) }
      case "list": return { type: "bulletList", attrs, content: b.text.split("\n").map((l) => ({ type: "listItem", content: [para(l.replace(/^\s*[-•]\s*/, ""))] })) }
      case "analysis": return { type: "analysisTable", attrs: { ...attrs, analysisId: b.analysis_id } }
      default: return { ...para(b.text), attrs }
    }
  })
  return { type: "doc", content: content.length ? content : [{ type: "paragraph" }] }
}

/** 單一頂層節點 → 段落；空段落回 null（不存檔） */
export function toBlock(n: PMNode): Pick<Block, "id" | "type" | "text" | "analysis_id"> | null {
  const id = n.attrs?.blockId ?? null
  if (n.type === "analysisTable") return { id, type: "analysis", text: "", analysis_id: n.attrs!.analysisId }
  const lines = (n.content ?? []).map((c) => (c.type === "listItem" ? (c.content ?? []).map((p) => inlineText(p.content)).join(" ") : inlineText(c.content)))
  const [type, text] = n.type === "heading" ? ["heading", inlineText(n.content)] as const
    : n.type === "blockquote" ? ["quote", lines.join("\n")] as const
    : n.type === "bulletList" ? ["list", lines.map((l) => `- ${l}`).join("\n")] as const
    : ["paragraph", inlineText(n.content)] as const
  return text.replace(/^- $/gm, "").trim() ? { id, type, text, analysis_id: null } : null
}
export const toBlocks = (doc: PMNode) => (doc.content ?? []).map(toBlock).filter((b) => b !== null)

export interface CiteItem { id: number; loc: string }
export function parseToken(token: string): { items: CiteItem[]; narrative: boolean } {
  return {
    narrative: /\|n\]$/.test(token),
    items: [...token.matchAll(/@S(\d+)(?::([^;\]|]+))?/g)].map((m) => ({ id: +m[1], loc: (m[2] ?? "").trim() })),
  }
}
export const makeToken = (items: CiteItem[], narrative: boolean) =>
  `[${items.map((i) => `@S${i.id}${i.loc ? `:${i.loc.replace(/[;\]|]/g, "")}` : ""}`).join(";")}${narrative ? "|n" : ""}]`

/** 純閱讀用：把 token 換成作者年份 */
export const showCites = (text: string, sources: Map<number, Source>) => text.replace(new RegExp(TOKEN.source, "g"), (t) => citeLabel(t, sources).label)

/** 編輯器內 chip 的顯示文字（正式格式由後端 apa.py 產生） */
export function citeLabel(token: string, sources: Map<number, Source>): { label: string; bad: boolean } {
  const { items, narrative } = parseToken(token)
  let bad = false
  const parts = items.map(({ id, loc }) => {
    const s = sources.get(id)
    if (!s) { bad = true; return `S${id} 不在文獻庫` }
    const inner = s.in_text.slice(1, -1)
    const k = Math.max(inner.lastIndexOf("，"), inner.lastIndexOf(", "))
    const who = inner.slice(0, k), year = inner.slice(k + 1).trim()
    const l = loc ? `，${loc}` : ""
    return narrative ? `${who.replace("、", "與").replace(" & ", " 與 ")}（${year}${l}）` : `${inner}${l}`
  })
  return { label: narrative ? parts.join("、") : `（${parts.join("；")}）`, bad }
}
