import { EditorContent, useEditorState, type Editor } from "@tiptap/react"
import { BookMarked, FileDown, Pencil } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router-dom"
import { activeBlock, sourceMap } from "@/components/editor"
import { Button, Dialog, Input, Notice } from "@/components/ui"
import { request, useProject, useSend } from "@/lib/api"
import type { Chapter, Section, Source } from "@/lib/types"
import { cn, nf } from "@/lib/utils"
import { CitePanel, Toolbar } from "./Toolbar"
import { SAVE_LABEL, countChars, settled, useSectionEditor, type SaveState } from "./useSectionEditor"

const ZH = "〇一二三四五六七八九"
const zh = (n: number) => n < 10 ? ZH[n] : n < 20 ? `十${n % 10 ? ZH[n % 10] : ""}` : n < 100 ? `${ZH[Math.floor(n / 10)]}十${n % 10 ? ZH[n % 10] : ""}` : String(n)

interface Handle { editor: Editor; toggleLock: () => void; flush: () => Promise<void> }

/** 整本論文連續編輯：每章一張紙，每節一個編輯器，共用上方工具列 */
export function FullEditor({ chapters, sources, jump, onActive }: { chapters: Chapter[]; sources: Source[]; jump: { id: number | null; n: number }; onActive: (sid: number) => void }) {
  const { base } = useProject()
  sourceMap.current = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources])
  const [sections, setSections] = useState<Map<number, Section>>()
  const [error, setError] = useState("")
  const ids = chapters.flatMap((c) => c.sections.map((s) => s.id))
  const key = ids.join()
  useEffect(() => {
    let live = true
    settled().then(() => request<Section[]>("GET", `${base}/sections`)).then((l) => live && setSections(new Map(l.map((s) => [s.id, s]))), (e) => live && setError(e.message))
    return () => { live = false }
  }, [base, key])

  const handles = useRef(new Map<number, Handle>())
  const [states, setStates] = useState<Record<number, SaveState>>({})
  const [current, setCurrent] = useState<number>()
  const register = useCallback((id: number, h: Handle | null) => {
    if (h) { handles.current.set(id, h); setCurrent((c) => c ?? id) }
    else { handles.current.delete(id); setCurrent((c) => c === id ? undefined : c) }
  }, [])
  const report = useCallback((id: number, s: SaveState) => setStates((m) => m[id] === s ? m : { ...m, [id]: s }), [])
  const focus = useCallback((id: number) => { setCurrent(id); onActive(id) }, [onActive])

  // 點左側章節時捲動過去；自己在內文移動游標時不捲
  const ready = !!sections
  useEffect(() => {
    if (!ready || !jump.id) return
    document.getElementById(`sec-${jump.id}`)?.scrollIntoView({ block: "start" })
    handles.current.get(jump.id)?.editor.commands.focus("start", { scrollIntoView: false })
  }, [ready, jump])

  const move = (id: number, dir: "up" | "down") => {
    const next = handles.current.get(ids[ids.indexOf(id) + (dir === "down" ? 1 : -1)])
    if (!next) return false
    next.editor.commands.focus(dir === "down" ? "start" : "end")
    return true
  }

  if (error) return <Notice tone="bad">{error}</Notice>
  if (!sections) return <p className="text-muted">載入中</p>
  const all = Object.values(states)
  const state = (["error", "saving", "dirty"] as const).find((s) => all.includes(s)) ?? "saved"
  const h = current === undefined ? undefined : handles.current.get(current)
  return (
    <div className="min-w-0">
      <div className="sticky top-0 z-20 mb-4 overflow-hidden rounded-lg border border-line bg-surface shadow-sm">
        {h && <SharedToolbar key={current} handle={h} sources={sources} preferred={sections.get(current!)?.settings.source_ids ?? []} />}
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-1.5 text-[13px]">
          <p role="status" className={state === "error" ? "text-mark" : "text-muted"}>全文 {nf(chapters.reduce((a, c) => a + c.sections.reduce((b, s) => b + s.chars, 0), 0))} 字　{SAVE_LABEL[state]}
            {state === "error" && <Button size="sm" variant="ghost" onClick={() => handles.current.forEach((x) => void x.flush().catch(() => {}))}>重試</Button>}</p>
          <Link to="../citations" className="inline-flex items-center gap-1 text-brand underline underline-offset-2"><FileDown className="size-4" />匯出 Word</Link>
        </div>
      </div>
      <div className="space-y-6">
        {chapters.map((c) => (
          <article key={c.id} className="sheet" aria-label={`第 ${c.number} 章`}>
            <Title level={2} prefix={`第${zh(c.number)}章`} title={c.title} path={`/chapters/${c.id}`} />
            {c.sections.map((s) => sections.has(s.id) && (
              <section key={s.id} id={`sec-${s.id}`} className="scroll-mt-36">
                <Title level={3} prefix={`第${zh(s.number)}節`} title={s.title} path={`/sections/${s.id}`} />
                <SectionBody section={sections.get(s.id)!} register={register} report={report} onFocus={focus} onMove={move} />
              </section>
            ))}
          </article>
        ))}
      </div>
    </div>
  )
}

function SharedToolbar({ handle, sources, preferred }: { handle: Handle; sources: Source[]; preferred: number[] }) {
  const [cite, setCite] = useState(false)
  const active = useEditorState({ editor: handle.editor, selector: ({ editor }) => activeBlock(editor) })
  return (
    <Toolbar editor={handle.editor} locked={!!active?.locked} onLock={handle.toggleLock}>
      <Button variant="ghost" size="sm" onClick={() => setCite(true)}><BookMarked />插入引用</Button>
      <Dialog open={cite} onOpenChange={setCite} title="插入引用" description="會插在游標所在的位置。">
        <CitePanel editor={handle.editor} sources={sources} preferred={preferred} onInserted={() => setCite(false)} />
      </Dialog>
    </Toolbar>
  )
}

function SectionBody({ section, register, report, onFocus, onMove }: { section: Section; register: (id: number, h: Handle | null) => void; report: (id: number, s: SaveState) => void; onFocus: (id: number) => void; onMove: (id: number, dir: "up" | "down") => boolean }) {
  const { editor, state, flush, toggleLock } = useSectionEditor(section, (_, dir) => onMove(section.id, dir))
  const lock = useRef(toggleLock)
  lock.current = toggleLock
  useEffect(() => { register(section.id, { editor, flush, toggleLock: () => void lock.current() }); return () => register(section.id, null) }, [register, section.id, editor, flush])
  useEffect(() => report(section.id, state), [report, section.id, state])
  const focusRef = useRef(onFocus)
  focusRef.current = onFocus
  useEffect(() => {
    const f = () => focusRef.current(section.id)
    editor.on("focus", f)
    return () => { editor.off("focus", f) }
  }, [editor, section.id])
  const empty = useEditorState({ editor, selector: ({ editor: e }) => countChars(e) === 0 && e.state.doc.childCount === 1 && e.state.doc.firstChild?.type.name === "paragraph" })
  return <div className="manuscript mb-6" data-empty={empty}><EditorContent editor={editor} /></div>
}

function Title({ level, prefix, title, path }: { level: 2 | 3; prefix: string; title: string; path: string }) {
  const [draft, setDraft] = useState<string | null>(null)
  const save = useSend<string>((t) => ({ method: "PATCH", path, body: { title: t } }), { success: "標題已更新", onSuccess: () => setDraft(null) })
  const Tag = `h${level}` as const
  const size = level === 2 ? "mb-6 text-[27px]" : "mt-6 mb-3 text-[21px]"
  if (draft !== null) return (
    <form className="my-4 flex flex-wrap items-center gap-2 font-sans" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) save.mutate(draft.trim()) }}>
      <span>{prefix}</span><Input autoFocus aria-label={`${prefix}標題`} className="min-w-40 flex-1" value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setDraft(null) }} />
      <Button type="submit" size="sm" loading={save.isPending}>儲存</Button><Button size="sm" variant="ghost" onClick={() => setDraft(null)}>取消</Button>
    </form>
  )
  return (
    <Tag className={cn("group text-center leading-snug font-bold break-words", size)}>{prefix}　{title}
      <button type="button" aria-label={`修改標題：${title}`} title="修改標題" className="ml-1.5 inline-grid size-6 place-items-center rounded align-middle text-muted opacity-60 hover:bg-sunken hover:opacity-100 focus-visible:opacity-100" onClick={() => setDraft(title)}><Pencil className="size-3.5" /></button>
    </Tag>
  )
}
