import { Extension, Node, mergeAttributes, type Editor } from "@tiptap/core"
import type { Node as PMNode } from "@tiptap/pm/model"
import { Plugin, PluginKey } from "@tiptap/pm/state"
import { Decoration, DecorationSet } from "@tiptap/pm/view"
import { NodeViewWrapper, ReactNodeViewRenderer, type NodeViewProps } from "@tiptap/react"
import StarterKit from "@tiptap/starter-kit"
import { useGet } from "@/lib/api"
import { citeLabel } from "@/lib/blocks"
import type { Analysis, Source } from "@/lib/types"
import { ApaTable } from "./shared"

export const FORCE = "thesis-force" // 帶此 meta 的交易可越過鎖定（載入、改 id、切換鎖定）

export const sourceMap: { current: Map<number, Source> } = { current: new Map() }

const Cite = Node.create({
  name: "cite", group: "inline", inline: true, atom: true, selectable: true,
  addAttributes: () => ({ token: { default: "", parseHTML: (e) => e.getAttribute("data-token"), renderHTML: (a) => ({ "data-token": a.token }) } }),
  parseHTML: () => [{ tag: "span[data-token]" }],
  renderHTML: ({ HTMLAttributes }) => ["span", mergeAttributes(HTMLAttributes, { class: "cite" })],
  renderText: ({ node }) => node.attrs.token,
  addNodeView: () => ({ node }) => {
    const dom = document.createElement("span")
    const { label, bad } = citeLabel(node.attrs.token, sourceMap.current)
    dom.className = bad ? "cite bad" : "cite"
    dom.textContent = label
    dom.title = node.attrs.token
    return { dom }
  },
})

function AnalysisView({ node }: NodeViewProps) {
  const { data, error } = useGet<Analysis>(`/analyses/${node.attrs.analysisId}`)
  return (
    <NodeViewWrapper data-drag-handle className="space-y-3 py-2" contentEditable={false}>
      {error ? <p className="text-mark">分析結果 {node.attrs.analysisId} 已不存在，請移除此表</p>
        : data?.result.tables.map((t, i) => <ApaTable key={i} table={t} />) ?? <p className="text-muted">載入表格中</p>}
    </NodeViewWrapper>
  )
}
const AnalysisTable = Node.create({
  name: "analysisTable", group: "block", atom: true, selectable: true,
  addAttributes: () => ({ analysisId: { default: null, rendered: false } }),
  renderHTML: () => ["div", { "data-analysis": "" }],
  addNodeView: () => ReactNodeViewRenderer(AnalysisView),
})

const topNodes = (doc: PMNode) => { const out: { node: PMNode; pos: number }[] = []; doc.forEach((node, pos) => out.push({ node, pos })); return out }

const Blocks = Extension.create({
  name: "thesisBlocks",
  addGlobalAttributes: () => [{
    types: ["paragraph", "heading", "blockquote", "bulletList", "analysisTable"],
    attributes: Object.fromEntries((["blockId", "locked", "origin"] as const).map((k) =>
      [k, { default: k === "locked" ? false : k === "origin" ? "human" : null, rendered: false, keepOnSplit: false }])),
  }],
  addProseMirrorPlugins: () => [new Plugin({
    key: new PluginKey("thesisBlocks"),
    filterTransaction(tr, state) {
      if (!tr.docChanged || tr.getMeta(FORCE)) return true
      const now = new Map(topNodes(tr.doc).filter((x) => x.node.attrs.blockId).map((x) => [x.node.attrs.blockId, x.node]))
      return topNodes(state.doc).every(({ node }) => !node.attrs.locked || !!now.get(node.attrs.blockId)?.eq(node))
    },
    props: {
      decorations(state) {
        const { from } = state.selection
        return DecorationSet.create(state.doc, topNodes(state.doc).map(({ node, pos }) => Decoration.node(pos, pos + node.nodeSize, {
          class: [from >= pos && from < pos + node.nodeSize && "is-active", node.attrs.locked && "is-locked", ["ai", "template"].includes(node.attrs.origin) && "is-ai"].filter(Boolean).join(" "),
          ...(node.attrs.blockId ? { "data-block": String(node.attrs.blockId) } : {}),
        })))
      },
    },
  })],
})

export const extensions = [
  StarterKit.configure({ code: false, codeBlock: false, strike: false, underline: false, link: false, orderedList: false, horizontalRule: false, trailingNode: false, heading: { levels: [3] } }),
  Cite, AnalysisTable, Blocks,
]

export function activeBlock(editor: Editor): { index: number; id: number | null; locked: boolean; origin: string; type: string } | null {
  const { from } = editor.state.selection
  const i = topNodes(editor.state.doc).findIndex(({ node, pos }) => from >= pos && from < pos + node.nodeSize)
  if (i < 0) return null
  const n = editor.state.doc.child(i)
  return { index: i, id: n.attrs.blockId, locked: n.attrs.locked, origin: n.attrs.origin, type: n.type.name }
}

/** 存檔後把伺服器給的 id 依序寫回（略過空段落），不進復原紀錄 */
export function assignIds(editor: Editor, ids: { id: number | null; locked: number; origin: string }[], isEmpty: (n: PMNode) => boolean) {
  const tr = editor.state.tr.setMeta(FORCE, true).setMeta("addToHistory", false).setMeta("preventUpdate", true)
  let k = 0
  for (const { node, pos } of topNodes(editor.state.doc)) {
    const b = isEmpty(node) ? undefined : ids[k++]
    const want = { blockId: b?.id ?? null, locked: !!b?.locked, origin: b?.origin ?? "human" }
    if ((Object.keys(want) as (keyof typeof want)[]).some((x) => node.attrs[x] !== want[x])) tr.setNodeMarkup(pos, undefined, { ...node.attrs, ...want })
  }
  if (tr.docChanged) editor.view.dispatch(tr)
}

export function replaceDoc(editor: Editor, json: object) {
  const doc = editor.schema.nodeFromJSON(json)
  editor.view.dispatch(editor.state.tr.replaceWith(0, editor.state.doc.content.size, doc.content).setMeta(FORCE, true).setMeta("addToHistory", false).setMeta("preventUpdate", true))
}
