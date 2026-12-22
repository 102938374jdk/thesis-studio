import { EditorContent, useEditorState } from "@tiptap/react"
import { useQueryClient } from "@tanstack/react-query"
import { Plus, Sparkles } from "lucide-react"
import { useCallback, useEffect, useMemo, useState } from "react"
import { useSearchParams } from "react-router-dom"
import { toast } from "sonner"
import { activeBlock, sourceMap } from "@/components/editor"
import { DiffView, Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Dialog, Empty, Field, Input, Notice, Select, Tabs, Textarea } from "@/components/ui"
import { FullEditor } from "@/components/writing/FullEditor"
import { CitePanel, Toolbar } from "@/components/writing/Toolbar"
import { SAVE_LABEL, countChars, settled, useSectionEditor } from "@/components/writing/useSectionEditor"
import { request, useGet, useProject, useSend } from "@/lib/api"
import { showCites } from "@/lib/blocks"
import type { Chapter, Revision, Section, SectionSettings, Source } from "@/lib/types"
import { cn, nf } from "@/lib/utils"

const MODE = "writing-mode"

export default function Writing() {
  const outline = useGet<Chapter[]>("/outline")
  const sources = useGet<Source[]>("/sources")
  const [params, setParams] = useSearchParams()
  const blockId = Number(params.get("block")) || null
  // 從別頁點某一段過來時，用逐節畫面才能定位到那一段
  const [mode, setMode] = useState(() => blockId || localStorage.getItem(MODE) === "section" ? "section" : "full")
  const first = outline.data?.[0]?.sections[0]?.id
  const sid = Number(params.get("section")) || first
  const [jump, setJump] = useState({ id: Number(params.get("section")) || null, n: 0 })
  const open = (id: number) => { setParams({ section: String(id) }); setJump((j) => ({ id, n: j.n + 1 })) }
  const follow = useCallback((id: number) => setParams({ section: String(id) }, { replace: true }), [setParams])
  const full = mode === "full"
  return (
    <Page title="寫作" sub={full ? "整本論文連在一起，點哪裡就改哪裡，會自動存檔。" : "先填本節設定，再產生草稿或自行書寫。提案要經過你採納才會進入正文。"}>
      <div role="group" aria-label="編輯方式" className="mb-4 inline-flex max-w-full flex-wrap gap-1 rounded-md bg-sunken p-1">
        {([["full", "整份編輯（像 Word）"], ["section", "逐節寫（設定與草稿）"]] as const).map(([v, label]) => (
          <button type="button" key={v} aria-pressed={mode === v} onClick={() => { localStorage.setItem(MODE, v); setMode(v) }}
            className={cn("rounded px-3 py-1.5 text-muted hover:text-ink", mode === v && "bg-surface font-medium text-brand shadow-sm")}>{label}</button>
        ))}
      </div>
      <div className="grid items-start gap-5 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <Load q={outline}>{(cs) => <Outline chapters={cs} current={sid} onOpen={open} />}</Load>
        <Load q={sources}>{(ss) => !sid || !outline.data ? <Empty title="沒有章節" />
          : full ? <FullEditor chapters={outline.data} sources={ss} jump={jump} onActive={follow} />
          : <SectionPane key={sid} sid={sid} sources={ss} blockId={blockId} />}</Load>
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
    settled().then(() => request<Section>("GET", `${base}/sections/${sid}`)).then((s) => live && setSection(s), (e) => live && setError(e.message))
    return () => { live = false }
  }, [base, sid])
  // chip 標籤由模組層級的對照表提供，需在建立 editor 前就緒
  sourceMap.current = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources])
  if (error) return <Notice tone="bad">{error}</Notice>
  return section ? <Workbench key={slug + sid} initial={section} sources={sources} blockId={blockId} /> : <p className="text-muted">載入中</p>
}

function Workbench({ initial, sources, blockId }: { initial: Section; sources: Source[]; blockId: number | null }) {
  const { editor, state, flush, load, toggleLock } = useSectionEditor(initial)

  useEffect(() => {
    if (!blockId) return
    editor.state.doc.forEach((n, pos) => { if (n.attrs.blockId === blockId) editor.commands.setTextSelection(pos + 1) })
    const t = setTimeout(() => document.querySelector(`[data-block="${blockId}"]`)?.scrollIntoView({ block: "center" }), 50)
    return () => clearTimeout(t)
  }, [blockId, editor])

  const active = useEditorState({ editor, selector: ({ editor: e }) => activeBlock(e) })
  const chars = useEditorState({ editor, selector: ({ editor: e }) => countChars(e) })

  return (
    <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0 space-y-4">
        <SettingsPanel section={initial} sources={sources} />
        <section className="rounded-lg border border-line bg-surface">
          <header className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-4">
            <h2 className="font-manuscript text-xl font-bold">第 {initial.chapter_number} 章第 {initial.number} 節　{initial.title}</h2>
            <p role="status" className={cn("text-[13px]", state === "error" ? "text-mark" : "text-muted")}>{nf(chars)} 字　{SAVE_LABEL[state]}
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
