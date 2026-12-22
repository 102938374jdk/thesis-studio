import { NodeSelection } from "@tiptap/pm/state"
import type { Node as PMNode } from "@tiptap/pm/model"
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react"
import { useQueryClient } from "@tanstack/react-query"
import { Bold, Heading, Italic, List, Lock, LockOpen, Plus, Quote, Redo2, Sparkles, Table2, Trash2, Undo2 } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useSearchParams } from "react-router-dom"
import { toast } from "sonner"
import { FORCE, activeBlock, assignIds, extensions, replaceDoc, sourceMap } from "@/components/editor"
import { DiffView, Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Dialog, Empty, Field, Input, Notice, Select, Tabs, Textarea } from "@/components/ui"
import { request, useGet, useProject, useSend } from "@/lib/api"
import { makeToken, parseToken, showCites, toBlock, toBlocks, toDoc } from "@/lib/blocks"
import type { Analysis, Chapter, Revision, Section, SectionSettings, Source } from "@/lib/types"
import { cn, nf } from "@/lib/utils"

export default function Writing() {
  const outline = useGet<Chapter[]>("/outline")
  const sources = useGet<Source[]>("/sources")
  const [params, setParams] = useSearchParams()
  const first = outline.data?.[0]?.sections[0]?.id
  const sid = Number(params.get("section")) || first
  const open = (id: number) => setParams({ section: String(id) })
  return (
    <Page title="寫作" sub="先填本節設定，再產生草稿或自行書寫。提案要經過你採納才會進入正文。">
      <div className="grid items-start gap-5 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <Load q={outline}>{(cs) => <Outline chapters={cs} current={sid} onOpen={open} />}</Load>
        <Load q={sources}>{(ss) => sid ? <SectionPane key={sid} sid={sid} sources={ss} blockId={Number(params.get("block")) || null} /> : <Empty title="沒有章節" />}</Load>
      </div>
    </Page>
  )
}

function Outline({ chapters, current, onOpen }: { chapters: Chapter[]; current?: number; onOpen: (id: number) => void }) {
  const [adding, setAdding] = useState<number | null>(null)
  const [title, setTitle] = useState("")
  const add = useSend<void, Section>(() => ({ method: "POST", path: "/sections", body: { chapter_id: adding, title: title.trim() } }), { onSuccess: (s) => { setAdding(null); setTitle(""); onOpen(s.id) } })
  return (
    <>
      <Select className="lg:hidden" aria-label="選擇章節" value={current} onChange={(e) => onOpen(+e.target.value)}>
        {chapters.map((c) => <optgroup key={c.id} label={`第 ${c.number} 章 ${c.title}`}>{c.sections.map((s) => <option key={s.id} value={s.id}>{c.number}.{s.number} {s.title}</option>)}</optgroup>)}
      </Select>
      <nav aria-label="章節" className="hidden space-y-3 lg:sticky lg:top-4 lg:block lg:max-h-[calc(100dvh-2rem)] lg:overflow-y-auto">
        {chapters.map((c) => (
          <div key={c.id}>
            <div className="flex items-center justify-between"><p className="text-[13px] font-semibold">第 {c.number} 章　{c.title}</p>
              <Button variant="ghost" size="icon" className="size-6" aria-label={`在第 ${c.number} 章新增一節`} onClick={() => setAdding(c.id)}><Plus /></Button></div>
            <ul>{c.sections.map((s) => <li key={s.id}><button type="button" onClick={() => onOpen(s.id)} aria-current={s.id === current ? "true" : undefined}
              className={cn("flex w-full items-baseline justify-between gap-2 rounded px-2 py-1 text-left text-[13px] hover:bg-brand-soft", s.id === current && "bg-brand-soft font-medium text-brand")}>
              <span>{c.number}.{s.number} {s.title}</span><span className="text-xs text-muted tabular-nums">{s.chars ? nf(s.chars) : ""}</span></button></li>)}</ul>
          </div>))}
      </nav>
      <Dialog open={adding !== null} onOpenChange={() => setAdding(null)} title="新增一節">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (title.trim()) add.mutate() }}><Input autoFocus aria-label="節標題" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="節標題" /><Button type="submit" loading={add.isPending}>新增</Button></form>
      </Dialog>
    </>
  )
}

function SectionPane({ sid, sources, blockId }: { sid: number; sources: Source[]; blockId: number | null }) {
  const { base, slug } = useProject()
  const [section, setSection] = useState<Section | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    let live = true
    request<Section>("GET", `${base}/sections/${sid}`).then((s) => live && setSection(s), (e) => live && setError(e.message))
    return () => { live = false }
  }, [base, sid])
  // chip 標籤由模組層級的對照表提供，需在建立 editor 前就緒
  sourceMap.current = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources])
  if (error) return <Notice tone="bad">{error}</Notice>
  return section ? <Workbench key={slug + sid} initial={section} sources={sources} blockId={blockId} /> : <p className="text-muted">載入中</p>
}

const emptyNode = (n: PMNode) => toBlock(n.toJSON()) === null
type SaveState = "saved" | "dirty" | "saving" | "error"

function Workbench({ initial, sources, blockId }: { initial: Section; sources: Source[]; blockId: number | null }) {
  const { base, slug } = useProject()
  const qc = useQueryClient()
  const [state, setState] = useState<SaveState>("saved")
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const chain = useRef<Promise<void>>(Promise.resolve())
  const last = useRef(JSON.stringify(toBlocks(toDoc(initial.blocks))))

  const editor = useEditor({
    extensions, content: toDoc(initial.blocks), immediatelyRender: true,
    editorProps: { attributes: { "aria-label": `${initial.title} 正文`, spellcheck: "false" } },
    onUpdate: () => { setState("dirty"); clearTimeout(timer.current); timer.current = setTimeout(() => void flush().catch(() => {}), 1200) },
  })

  /** 依序存檔；回傳時保證目前內容已在伺服器 */
  const flush = useCallback((): Promise<void> => {
    clearTimeout(timer.current)
    const job = chain.current.catch(() => {}).then(async () => {
      const blocks = toBlocks(editor.getJSON() as never)
      const key = JSON.stringify(blocks)
      if (key === last.current) { setState("saved"); return }
      setState("saving")
      try {
        const s = await request<Section>("PUT", `${base}/sections/${initial.id}/blocks`, { blocks })
        if (editor.isDestroyed) return
        if (JSON.stringify(toBlocks(editor.getJSON() as never)) === key) {
          assignIds(editor, s.blocks, emptyNode)
          last.current = JSON.stringify(toBlocks(editor.getJSON() as never))
          setState("saved")
        } else setState("dirty")
        for (const k of ["/outline", "/health", "/graph", "/citations/report"]) qc.invalidateQueries({ queryKey: [slug, k] })
      } catch (e) { setState("error"); toast.error(`尚未存檔：${(e as Error).message}`); throw e }
    })
    chain.current = job
    return job
  }, [editor, base, slug, initial.id, qc])

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (state !== "saved") e.preventDefault() }
    addEventListener("beforeunload", warn)
    return () => removeEventListener("beforeunload", warn)
  }, [state])
  const flushRef = useRef(flush)
  flushRef.current = flush
  useEffect(() => () => { if (timer.current) void flushRef.current().catch(() => {}) }, [])

  const load = useCallback((s: Section) => {
    replaceDoc(editor, toDoc(s.blocks))
    last.current = JSON.stringify(toBlocks(editor.getJSON() as never))
    setState("saved")
  }, [editor])

  useEffect(() => {
    if (!blockId) return
    editor.state.doc.forEach((n, pos) => { if (n.attrs.blockId === blockId) editor.commands.setTextSelection(pos + 1) })
    const t = setTimeout(() => document.querySelector(`[data-block="${blockId}"]`)?.scrollIntoView({ block: "center" }), 50)
    return () => clearTimeout(t)
  }, [blockId, editor])

  const active = useEditorState({ editor, selector: ({ editor: e }) => activeBlock(e) })
  const chars = useEditorState({ editor, selector: ({ editor: e }) => toBlocks(e.getJSON() as never).reduce((a, b) => a + b.text.length, 0) })

  const toggleLock = async () => {
    try {
      await flush()
      const b = activeBlock(editor)
      if (!b?.id) return toast.error("空白段落不能鎖定")
      await request("PATCH", `${base}/blocks/${b.id}/lock`, { locked: !b.locked })
      let pos = -1
      editor.state.doc.forEach((n, p) => { if (n.attrs.blockId === b.id) pos = p })
      if (pos >= 0) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...editor.state.doc.nodeAt(pos)!.attrs, locked: !b.locked }).setMeta(FORCE, true).setMeta("addToHistory", false).setMeta("preventUpdate", true))
      qc.invalidateQueries({ queryKey: [slug, "/outline"] })
    } catch (e) { toast.error((e as Error).message) }
  }

  return (
    <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0 space-y-4">
        <SettingsPanel section={initial} sources={sources} />
        <section className="rounded-lg border border-line bg-surface">
          <header className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-4">
            <h2 className="font-manuscript text-xl font-bold">第 {initial.chapter_number} 章第 {initial.number} 節　{initial.title}</h2>
            <p role="status" className={cn("text-[13px]", state === "error" ? "text-mark" : "text-muted")}>{nf(chars)} 字　{{ saved: "已存檔", dirty: "編輯中", saving: "存檔中", error: "存檔失敗" }[state]}
              {state === "error" && <Button size="sm" variant="ghost" onClick={() => void flush().catch(() => {})}>重試</Button>}</p>
          </header>
          <Toolbar editor={editor} locked={!!active?.locked} onLock={toggleLock} />
          <div className="manuscript px-3 py-3 sm:px-8"><EditorContent editor={editor} /></div>
        </section>
      </div>
      <aside className="min-w-0 xl:sticky xl:top-4 xl:max-h-[calc(100dvh-2rem)] xl:overflow-y-auto">
        <Tabs tabs={[
          { value: "ai", label: "草稿與改寫", content: <Proposals section={initial} active={active} flush={flush} onAccepted={load} /> },
          { value: "cite", label: "插入引用", content: <CitePanel editor={editor} sources={sources} preferred={initial.settings.source_ids} /> },
        ]} />
      </aside>
    </div>
  )
}

function SettingsPanel({ section, sources }: { section: Section; sources: Source[] }) {
  const [s, setS] = useState<SectionSettings>(section.settings)
  const [saved, setSaved] = useState(JSON.stringify(section.settings))
  const [find, setFind] = useState("")
  const save = useSend<void, Section>(() => ({ method: "PUT", path: `/sections/${section.id}/settings`, body: s }), { success: "本節設定已儲存", onSuccess: (r) => setSaved(JSON.stringify(r.settings)) })
  const area = (k: "research_questions" | "operational_definitions" | "extra_arguments" | "instruction", label: string, ph: string) =>
    <Field label={label}><Textarea value={s[k]} placeholder={ph} onChange={(e) => setS({ ...s, [k]: e.target.value })} /></Field>
  const list = sources.filter((x) => !find || `${x.title}${x.in_text}`.toLowerCase().includes(find.toLowerCase()))
  const dirty = JSON.stringify(s) !== saved
  return (
    <details className="rounded-lg border border-line bg-surface" open={section.blocks.length === 0}>
      <summary className="px-4 py-3 font-medium">本節設定<span className="ml-3 text-[13px] font-normal text-muted">指定文獻 {s.source_ids.length} 筆{dirty && "，尚未儲存"}</span></summary>
      <div className="grid gap-4 border-t border-line p-4 md:grid-cols-2">
        {area("research_questions", "研究問題", "一行一題")}
        {area("operational_definitions", "操作型定義", "自我效能：受試者在教師自我效能量表的平均得分")}
        {area("extra_arguments", "補充論點", "你自己的主張或觀察")}
        {area("instruction", "修改指令", "先談理論，再談本土研究")}
        <fieldset className="md:col-span-2"><legend className="mb-1 text-[13px] font-medium">指定引用文獻<span className="ml-2 font-normal text-muted">未勾選時可引用整個文獻庫</span></legend>
          {sources.length === 0 ? <p className="text-[13px] text-muted">文獻庫是空的。</p> : <>
            <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="篩選文獻" aria-label="篩選文獻" className="mb-2 max-w-xs" />
            <div className="max-h-52 space-y-1.5 overflow-y-auto rounded-md border border-line p-2.5 text-[13px]">{list.map((x) => <Checkbox key={x.id} checked={s.source_ids.includes(x.id)} label={<>S{x.id} {x.in_text} {x.title}</>}
              onCheckedChange={(c) => setS({ ...s, source_ids: c ? [...s.source_ids, x.id] : s.source_ids.filter((i) => i !== x.id) })} />)}</div></>}
        </fieldset>
        <div className="md:col-span-2"><Button onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty}>儲存設定</Button></div>
      </div>
    </details>
  )
}

function Toolbar({ editor, locked, onLock }: { editor: Editor; locked: boolean; onLock: () => void }) {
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

function CitePanel({ editor, sources, preferred }: { editor: Editor; sources: Source[]; preferred: number[] }) {
  const [find, setFind] = useState("")
  const [narrative, setNarrative] = useState(false)
  const list = [...sources].filter((s) => !find || `${s.title}${s.reference}`.toLowerCase().includes(find.toLowerCase())).sort((a, b) => +preferred.includes(b.id) - +preferred.includes(a.id))
  const insert = (id: number) => {
    const sel = editor.state.selection
    const cur = sel instanceof NodeSelection && sel.node.type.name === "cite" ? parseToken(sel.node.attrs.token) : null
    const token = cur ? makeToken([...cur.items.filter((i) => i.id !== id), { id, loc: "" }], cur.narrative) : makeToken([{ id, loc: "" }], narrative)
    if (!editor.chain().focus().insertContent({ type: "cite", attrs: { token } }).run()) toast.error("這個位置不能插入引用（段落可能已鎖定）")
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

function Proposals({ section, active, flush, onAccepted }: { section: Section; active: ReturnType<typeof activeBlock>; flush: () => Promise<void>; onAccepted: (s: Section) => void }) {
  const { base, slug } = useProject()
  const qc = useQueryClient()
  const path = `/revisions?section_id=${section.id}`
  const list = useGet<Revision[]>(path)
  const [text, setText] = useState("")
  const [busy, setBusy] = useState<"section" | "block" | number | null>(null)
  const run = async (key: "section" | "block" | number, f: () => Promise<void>) => {
    setBusy(key)
    try { await flush(); await f(); await qc.invalidateQueries({ queryKey: [slug] }) } catch (e) { toast.error((e as Error).message, { duration: 8000 }) } finally { setBusy(null) }
  }
  const propose = (block: boolean) => run(block ? "block" : "section", async () => {
    await request("POST", `${base}/revisions`, { section_id: section.id, block_id: block ? active!.id : null, instruction: text.trim() })
    setText("")
  })
  const canBlock = !!active && !active.locked && active.type !== "analysisTable" && active.id !== null
  return (
    <div className="space-y-4">
      <Card className="space-y-3">
        <Field label="這次的指令（可留空）"><Textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="把這段改成先講研究結果，再指出樣本限制" /></Field>
        <div className="flex flex-wrap gap-2"><Button loading={busy === "block"} disabled={!canBlock || busy !== null} onClick={() => propose(true)}><Sparkles />改寫目前段落</Button>
          <Button variant="outline" loading={busy === "section"} disabled={busy !== null} onClick={() => propose(false)}>產生本節草稿</Button></div>
        <p className="text-xs text-muted">{active?.locked ? "目前段落已鎖定，不會被改寫。" : "產生草稿會使用「已儲存」的本節設定，新段落接在本節最後。"}</p>
      </Card>
      <Load q={list}>{(rs) => rs.length === 0 ? <p className="text-center text-[13px] text-muted">沒有待處理的提案</p> : <>{rs.map((r) => <RevisionCard key={r.id} r={r} busy={busy !== null}
        accept={(t) => run(r.id, async () => onAccepted(await request<Section>("POST", `${base}/revisions/${r.id}/accept`, { text: t })))}
        reject={() => run(r.id, async () => { await request("POST", `${base}/revisions/${r.id}/reject`) })} />)}</>}</Load>
    </div>
  )
}

function RevisionCard({ r, accept, reject, busy }: { r: Revision; accept: (t: string) => void; reject: () => void; busy: boolean }) {
  const [text, setText] = useState(r.after_text)
  const [editing, setEditing] = useState(false)
  const g = r.report
  const show = (t: string) => showCites(t, sourceMap.current)
  const bad = [...g.unknown_ids.map((i) => `S${i} 不在文獻庫`), ...g.outside_ids.map((i) => `S${i} 不在本節指定文獻`), ...g.unmatched_manual.map((t) => `「${t}」查無來源`)]
  return (
    <Card className="space-y-3">
      <CardTitle sub={r.instruction || undefined}>{r.block_id ? "段落改寫" : "本節草稿"}<Badge className="ml-2">{r.provider === "offline" ? "離線樣板" : r.provider}</Badge></CardTitle>
      {editing ? <Textarea className="min-h-56 font-manuscript text-base" value={text} onChange={(e) => setText(e.target.value)} aria-label="編輯提案" />
        : r.block_id ? <DiffView before={show(r.before_text)} after={show(text)} /> : <div className="rounded-md border border-line p-3 font-manuscript text-base leading-loose whitespace-pre-wrap"><Rich text={show(text)} /></div>}
      {bad.length > 0 ? <Notice tone="bad">{bad.map((b) => <p key={b}>{b}</p>)}</Notice> : <Notice tone="ok">引用都來自文獻庫（{g.cited_ids.length} 筆）</Notice>}
      {g.unsupported_numbers.length > 0 && <Notice>這些數字不在提供的資料中，請核對：{g.unsupported_numbers.join("、")}</Notice>}
      {g.uncited_claims.length > 0 && <Notice>可能需要出處：{g.uncited_claims.map((c) => <p key={c}>{c}</p>)}</Notice>}
      <div className="flex flex-wrap gap-2"><Button size="sm" disabled={busy} onClick={() => accept(text)}>採納</Button><Button size="sm" variant="outline" onClick={() => setEditing(!editing)}>{editing ? "看差異" : "先編輯"}</Button><Button size="sm" variant="ghost" disabled={busy} onClick={reject}>不採用</Button></div>
    </Card>
  )
}
