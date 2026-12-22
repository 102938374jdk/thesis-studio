import { NodeSelection } from "@tiptap/pm/state"
import { useEditorState, type Editor } from "@tiptap/react"
import { Bold, Heading, Italic, List, Lock, LockOpen, Quote, Redo2, Table2, Trash2, Undo2 } from "lucide-react"
import { useState, type ReactNode } from "react"
import { toast } from "sonner"
import { Badge, Button, Checkbox, Dialog, Empty, Input } from "@/components/ui"
import { useGet } from "@/lib/api"
import { makeToken, parseToken } from "@/lib/blocks"
import type { Analysis, Source } from "@/lib/types"
import { cn } from "@/lib/utils"

export function Toolbar({ editor, locked, onLock, children }: { editor: Editor; locked: boolean; onLock: () => void; children?: ReactNode }) {
  const [pick, setPick] = useState(false)
  const st = useEditorState({ editor, selector: ({ editor: e }) => {
    const sel = e.state.selection
    return { bold: e.isActive("bold"), italic: e.isActive("italic"), heading: e.isActive("heading"), quote: e.isActive("blockquote"), list: e.isActive("bulletList"),
      cite: sel instanceof NodeSelection && sel.node.type.name === "cite" ? (sel.node.attrs.token as string) : null, undo: e.can().undo(), redo: e.can().redo() }
  } })
  const btn = (label: string, Icon: typeof Bold, on: boolean, run: () => void, disabled = false) =>
    <Button key={label} variant="ghost" size="icon" aria-label={label} title={label} aria-pressed={on} disabled={disabled} className={cn(on && "bg-brand-soft text-brand")} onMouseDown={(e) => e.preventDefault()} onClick={run}><Icon /></Button>
  const c = () => editor.chain().focus()
  return (
    <div className="sticky top-0 z-10 border-b border-line bg-surface px-3 py-1.5">
      <div role="toolbar" aria-label="格式" className="flex flex-wrap items-center gap-0.5">
        {btn("復原", Undo2, false, () => c().undo().run(), !st.undo)}{btn("重做", Redo2, false, () => c().redo().run(), !st.redo)}
        {btn("粗體", Bold, st.bold, () => c().toggleBold().run(), locked)}{btn("斜體", Italic, st.italic, () => c().toggleItalic().run(), locked)}
        {btn("小標題", Heading, st.heading, () => c().toggleHeading({ level: 3 }).run(), locked)}{btn("引文", Quote, st.quote, () => c().toggleBlockquote().run(), locked)}
        {btn("清單", List, st.list, () => c().toggleBulletList().run(), locked)}
        <Button variant="ghost" size="sm" onClick={() => setPick(true)}><Table2 />插入分析表</Button>
        {children}
        <Button variant="ghost" size="sm" aria-pressed={locked} className={cn("ml-auto", locked && "bg-sunken")} onClick={onLock}>{locked ? <><LockOpen />解除鎖定</> : <><Lock />鎖定段落</>}</Button>
      </div>
      {st.cite && !locked && <CiteEditor key={st.cite} token={st.cite} editor={editor} />}
      <AnalysisPicker open={pick} onOpenChange={setPick} onPick={(id) => {
        const { $from } = editor.state.selection
        const pos = $from.depth ? $from.after(1) : $from.pos + ($from.nodeAfter?.nodeSize ?? 0)
        editor.chain().insertContentAt(pos, { type: "analysisTable", attrs: { analysisId: id } }).run(); setPick(false)
      }} />
    </div>
  )
}

function CiteEditor({ token, editor }: { token: string; editor: Editor }) {
  const { items, narrative } = parseToken(token)
  const [locs, setLocs] = useState(items.map((i) => i.loc))
  const apply = (nar: boolean, l = locs) => {
    const { from } = editor.state.selection
    editor.chain().updateAttributes("cite", { token: makeToken(items.map((i, k) => ({ ...i, loc: l[k].trim() })), nar) }).setNodeSelection(from).run()
  }
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-3 rounded-md bg-sunken px-3 py-2 text-[13px]">
      <Checkbox checked={narrative} onCheckedChange={(v) => apply(v)} label="敘述式：作者（年份）" />
      {items.map((it, k) => <label key={k} className="flex items-center gap-1.5">S{it.id} 頁碼<Input className="h-7 w-24" placeholder="p. 5" value={locs[k]} onChange={(e) => setLocs(locs.map((x, j) => j === k ? e.target.value : x))} onKeyDown={(e) => { if (e.key === "Enter") apply(narrative) }} /></label>)}
      <Button size="sm" variant="outline" onClick={() => apply(narrative)}>套用頁碼</Button>
      <Button size="sm" variant="ghost" onClick={() => editor.chain().focus().deleteSelection().run()}><Trash2 />移除</Button>
    </div>
  )
}

function AnalysisPicker({ open, onOpenChange, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; onPick: (id: number) => void }) {
  const { data } = useGet<Analysis[]>(open ? "/analyses" : null)
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="插入分析表" description="以 APA 三線表放進正文，匯出時自動編號。">
      {data?.length === 0 ? <Empty title="還沒有分析結果">先到「量化分析」執行分析。</Empty> : <ul className="divide-y divide-line">{data?.map((a) => <li key={a.id}><button type="button" className="w-full px-2 py-2 text-left hover:bg-sunken" onClick={() => onPick(a.id)}>{a.title}<span className="ml-2 text-xs text-muted">{a.created_at}</span></button></li>)}</ul>}
    </Dialog>
  )
}

export function CitePanel({ editor, sources, preferred, onInserted }: { editor: Editor; sources: Source[]; preferred: number[]; onInserted?: () => void }) {
  const [find, setFind] = useState("")
  const [narrative, setNarrative] = useState(false)
  const list = [...sources].filter((s) => !find || `${s.title}${s.reference}`.toLowerCase().includes(find.toLowerCase())).sort((a, b) => +preferred.includes(b.id) - +preferred.includes(a.id))
  const insert = (id: number) => {
    const sel = editor.state.selection
    const cur = sel instanceof NodeSelection && sel.node.type.name === "cite" ? parseToken(sel.node.attrs.token) : null
    const token = cur ? makeToken([...cur.items.filter((i) => i.id !== id), { id, loc: "" }], cur.narrative) : makeToken([{ id, loc: "" }], narrative)
    if (!editor.chain().focus().insertContent({ type: "cite", attrs: { token } }).run()) toast.error("這個位置不能插入引用（段落可能已鎖定）")
    else onInserted?.()
  }
  return (
    <div className="space-y-3">
      <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="搜尋文獻" aria-label="搜尋文獻" />
      <Checkbox checked={narrative} onCheckedChange={setNarrative} label="敘述式：作者（年份）" />
      <p className="text-xs text-muted">先點選正文中的引用再加入，可合併成同一組括號。</p>
      <ul className="divide-y divide-line rounded-md border border-line bg-surface">{list.map((s) => (
        <li key={s.id} className="flex items-start gap-2 p-2.5 text-[13px]"><div className="min-w-0 flex-1 break-words"><p className="font-medium">{s.in_text}{preferred.includes(s.id) && <Badge tone="brand" className="ml-1.5">本節指定</Badge>}</p><p className="line-clamp-2 text-muted">{s.title}</p></div>
          <Button size="sm" variant="outline" onMouseDown={(e) => e.preventDefault()} onClick={() => insert(s.id)}>插入</Button></li>))}
        {list.length === 0 && <li className="p-4 text-center text-muted">沒有符合的文獻</li>}</ul>
    </div>
  )
}
