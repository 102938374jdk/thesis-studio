import { useQuery } from "@tanstack/react-query"
import { BadgeCheck, FileText, Plus, Search, Trash2, Upload } from "lucide-react"
import { useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, Checkbox, Confirm, Dialog, Empty, Field, Input, Notice, Select, Tabs, Textarea } from "@/components/ui"
import { request, useGet, useProject, useSend } from "@/lib/api"
import type { Author, Source } from "@/lib/types"
import { cn } from "@/lib/utils"

const TYPES: Record<string, string> = { article: "期刊論文", book: "專書", chapter: "專書章節", thesis: "學位論文", conference: "研討會論文", web: "網頁", other: "其他" }
const METHODS: Record<string, string> = { "": "未標註", quantitative: "量化", qualitative: "質性", mixed: "混合", review: "回顧／統合分析" }
const DIRS: Record<string, string> = { "": "未標註", positive: "正向關聯", negative: "負向關聯", null: "未達顯著", mixed: "結果不一致" }
const ROLES: Record<string, string> = { iv: "自變項", dv: "依變項", mediator: "中介", moderator: "調節", control: "控制", other: "其他" }
interface UploadResult { added: { id: number; title: string; note: string }[]; skipped: { title: string }[]; errors: { file: string; detail: string }[] }

export default function Library() {
  const q = useGet<Source[]>("/sources")
  const [sel, setSel] = useState<Source | "new" | null>(null)
  const [filter, setFilter] = useState("")
  const [report, setReport] = useState<UploadResult | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const up = useSend<FileList, UploadResult>((files) => {
    const d = new FormData(); for (const f of files) d.append("files", f)
    return { method: "POST", path: "/sources/upload", body: d }
  }, { success: (r) => `新增 ${r.added.length} 筆，略過重複 ${r.skipped.length} 筆`, onSuccess: (r) => setReport(r.errors.length || r.added.some((a) => a.note) ? r : null) })
  const verify = useSend<Source>((s) => ({ method: "PATCH", path: `/sources/${s.id}`, body: { verified: !s.verified } }))

  return (
    <Page title="文獻庫" sub="AI 產生論述時只能引用這裡的文獻。自動擷取的書目與變項請核對後再使用。"
      actions={<><Button variant="outline" onClick={() => setSel("new")}><Plus />手動新增</Button>
        <Button onClick={() => input.current?.click()} loading={up.isPending}><Upload />上傳文獻</Button>
        <input ref={input} type="file" hidden multiple accept=".pdf,.txt,.md,.bib,.bibtex,.ris" onChange={(e) => { if (e.target.files?.length) up.mutate(e.target.files); e.target.value = "" }} /></>}>
      {report && <Notice className="mb-4">{report.errors.map((e, i) => <p key={i}>{e.file}：{e.detail}</p>)}{report.added.filter((a) => a.note).map((a) => <p key={a.id}>{a.title}：{a.note}</p>)}</Notice>}
      <Tabs tabs={[
        { value: "list", label: "書目", content: <Load q={q}>{(all) => {
          const k = filter.trim().toLowerCase()
          const rows = all.filter((s) => !k || `${s.title}${s.reference}${s.population}${s.variables.map((v) => v.name).join()}`.toLowerCase().includes(k))
          return all.length === 0 ? <Empty title="文獻庫是空的" action={<Button onClick={() => input.current?.click()}><Upload />上傳文獻</Button>}>支援 PDF、TXT，以及 Zotero、EndNote 匯出的 BibTeX、RIS。</Empty> : (
            <div className="space-y-3">
              <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="篩選題名、作者、變項或對象" aria-label="篩選書目" className="max-w-md" />
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
                {rows.map((s) => (
                  <li key={s.id} className="flex flex-wrap items-start gap-x-3 gap-y-1.5 p-3 sm:flex-nowrap">
                    <span className="mt-0.5 w-9 shrink-0 text-[13px] text-muted tabular-nums">S{s.id}</span>
                    <div className="min-w-0 flex-1 basis-48 space-y-1.5">
                      <button type="button" className="w-full text-left font-manuscript text-base wrap-anywhere hover:underline" onClick={() => setSel(s)}><Rich text={s.reference} /></button>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge>{TYPES[s.type]}</Badge>{s.method && <Badge>{METHODS[s.method]}</Badge>}{s.population && <Badge>{s.population}{s.sample_size ? ` ${s.sample_size}` : ""}</Badge>}
                        {s.variables.map((v) => <Badge key={v.name} tone="brand">{v.name}</Badge>)}
                        {s.missing_fields.length > 0 && <Badge tone="warn">缺 {s.missing_fields.join("、")}</Badge>}
                      </div>
                    </div>
                    <Button variant="ghost" size="sm" aria-pressed={!!s.verified} onClick={() => verify.mutate(s)} className={cn("max-sm:ml-9", s.verified ? "text-ok" : "text-muted")}><BadgeCheck />{s.verified ? "已核對" : "待核對"}</Button>
                  </li>
                ))}
                {rows.length === 0 && <li className="p-6 text-center text-muted">沒有符合「{filter}」的書目</li>}
              </ul>
            </div>)
        }}</Load> },
        { value: "search", label: "全文搜尋", content: <SearchPanel onOpen={(id) => setSel(q.data?.find((s) => s.id === id) ?? null)} /> },
      ]} />
      {sel && <SourceDialog key={sel === "new" ? "new" : sel.id} source={sel === "new" ? null : sel} onClose={() => setSel(null)} />}
    </Page>
  )
}

interface Hit { id: number; source_id: number; page: number | null; text: string; title: string; year: string; exact: boolean }
function SearchPanel({ onOpen }: { onOpen: (id: number) => void }) {
  const { slug, base } = useProject()
  const [text, setText] = useState("")
  const [query, setQuery] = useState("")
  const [mode, setMode] = useState("hybrid")
  const q = useQuery({ queryKey: [slug, "search", query, mode], enabled: !!query, queryFn: () => request<Hit[]>("GET", `${base}/search?${new URLSearchParams({ q: query, mode })}`) })
  return (
    <div className="space-y-4">
      <form className="flex max-w-2xl flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(text.trim()) }}>
        <Input className="min-w-48 flex-1" value={text} onChange={(e) => setText(e.target.value)} placeholder="搜尋全文與摘要" aria-label="搜尋字詞" />
        <Select className="w-40" value={mode} onChange={(e) => setMode(e.target.value)} aria-label="搜尋方式"><option value="hybrid">全文＋相似</option><option value="fulltext">只找完全符合</option><option value="vector">只找相似內容</option></Select>
        <Button type="submit"><Search />搜尋</Button>
      </form>
      {query && <Load q={q}>{(hits) => hits.length === 0 ? <Empty title={`找不到「${query}」`}>可改用「全文＋相似」，或確認 PDF 是否為掃描檔。</Empty> :
        <ul className="space-y-2">{hits.map((h) => (
          <li key={h.id}><Card className="p-3">
            <button type="button" className="text-left font-medium hover:underline" onClick={() => onOpen(h.source_id)}>S{h.source_id}　{h.title}（{h.year}）{h.page ? `　頁 ${h.page}` : ""}</button>
            {!h.exact && <Badge className="ml-2">相似內容</Badge>}
            <p className="mt-1 line-clamp-4 text-[13px] whitespace-pre-line"><Mark text={h.text} terms={query.split(/\s+/)} /></p>
          </Card></li>))}</ul>}</Load>}
    </div>
  )
}
function Mark({ text, terms }: { text: string; terms: string[] }) {
  const t = terms.filter(Boolean)
  const re = new RegExp(`(${t.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi")
  return <>{text.split(re).map((p, i) => i % 2 ? <mark key={i} className="bg-warn-soft text-warn">{p}</mark> : p)}</>
}

const formatAuthors = (a: Author[]) => a.map((x) => x.literal ?? [x.family, x.given].filter(Boolean).join(", ")).join("\n")
const parseAuthors = (t: string): Author[] => t.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
  const m = l.split(/[,，]/)
  return m.length > 1 ? { family: m[0].trim(), given: m.slice(1).join(" ").trim() } : { literal: l }
})

function SourceDialog({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const { slug } = useProject()
  const init = useMemo(() => ({
    type: "article", lang: "zh", title: "", year: "", container: "", volume: "", issue: "", pages: "", publisher: "", doi: "", url: "", abstract: "",
    method: "", population: "", findings: "", direction: "", notes: "", ...source,
    authorsText: formatAuthors(source?.authors ?? []), keywordsText: source?.keywords.join("、") ?? "", size: source?.sample_size?.toString() ?? "", verified: !!source?.verified,
    vars: source?.variables ?? [],
  }), [source])
  const [f, setF] = useState(init)
  const [del, setDel] = useState(false)
  const set = (k: string) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }))
  const save = useSend<void, Source>(() => {
    const pick = Object.fromEntries(["type", "lang", "title", "year", "container", "volume", "issue", "pages", "publisher", "doi", "url", "abstract", "method", "population", "findings", "direction", "notes", "verified"].map((k) => [k, f[k as keyof typeof f]]))
    const body = { ...pick, authors: parseAuthors(f.authorsText), keywords: f.keywordsText.split(/[、,，;；]/).map((k) => k.trim()).filter(Boolean), sample_size: f.size ? parseInt(f.size) : null, variables: f.vars.filter((v) => v.name.trim()) }
    return source ? { method: "PATCH", path: `/sources/${source.id}`, body } : { method: "POST", path: "/sources", body }
  }, { success: "已儲存", onSuccess: onClose })
  const remove = useSend<void>(() => ({ method: "DELETE", path: `/sources/${source!.id}` }), { onSuccess: () => { toast.success("已刪除"); onClose() } })
  const text = (k: keyof typeof f, label: string, cls = "") => <Field label={label} className={cls}><Input value={String(f[k] ?? "")} onChange={set(k)} /></Field>
  return (
    <Dialog open wide onOpenChange={onClose} title={source ? `S${source.id} 文獻資料` : "新增文獻"}>
      {source && <div className="mb-4 rounded-md bg-sunken p-3 font-manuscript text-base break-words"><Rich text={source.reference} /><p className="mt-1 text-muted">內文：{source.in_text}</p></div>}
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <div className="grid gap-3 sm:grid-cols-6">
          <Field label="類型" className="sm:col-span-2"><Select value={f.type} onChange={set("type")}>{Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
          <Field label="格式語言" className="sm:col-span-2"><Select value={f.lang} onChange={set("lang")}><option value="zh">中文</option><option value="en">英文</option></Select></Field>
          {text("year", "年份", "sm:col-span-2")}
          <Field label="題名" className="sm:col-span-6"><Input value={f.title} onChange={set("title")} required /></Field>
          <Field label="作者（一行一位）" hint="格式：姓, 名。機構作者直接寫全名。" className="sm:col-span-6"><Textarea value={f.authorsText} onChange={set("authorsText")} /></Field>
          {text("container", "期刊、書名或網站", "sm:col-span-3")}{text("volume", "卷")}{text("issue", "期")}{text("pages", "頁碼")}
          {text("publisher", "出版社或學校", "sm:col-span-2")}{text("doi", "DOI", "sm:col-span-2")}{text("url", "網址", "sm:col-span-2")}
        </div>
        <Field label="摘要"><Textarea className="min-h-28" value={f.abstract} onChange={set("abstract")} /></Field>
        <div className="grid gap-3 border-t border-line pt-4 sm:grid-cols-4">
          <Field label="研究方法"><Select value={f.method} onChange={set("method")}>{Object.entries(METHODS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
          {text("population", "研究對象")}
          <Field label="樣本數"><Input type="number" min={1} value={f.size} onChange={set("size")} /></Field>
          <Field label="結論方向"><Select value={f.direction} onChange={set("direction")}>{Object.entries(DIRS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
          <Field label="主要發現" hint="寫作與缺口分析會直接使用這一欄。" className="sm:col-span-4"><Textarea value={f.findings} onChange={set("findings")} /></Field>
        </div>
        <fieldset className="space-y-2"><legend className="text-[13px] font-medium">變項</legend>
          {f.vars.map((v, i) => {
            const upd = (p: Partial<typeof v>) => setF((x) => ({ ...x, vars: x.vars.map((y, j) => j === i ? { ...y, ...p } : y) }))
            return <div key={i} className="flex gap-2"><Input value={v.name} aria-label="變項名稱" onChange={(e) => upd({ name: e.target.value })} />
              <Select className="w-28 shrink-0" value={v.role} aria-label="變項角色" onChange={(e) => upd({ role: e.target.value })}>{Object.entries(ROLES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
              <Button variant="ghost" size="icon" aria-label="移除變項" onClick={() => setF((x) => ({ ...x, vars: x.vars.filter((_, j) => j !== i) }))}><Trash2 /></Button></div>
          })}
          <Button variant="outline" size="sm" onClick={() => setF((x) => ({ ...x, vars: [...x.vars, { name: "", role: "iv" }] }))}><Plus />加入變項</Button>
        </fieldset>
        <Field label="關鍵詞（以頓號分隔）"><Input value={f.keywordsText} onChange={set("keywordsText")} /></Field>
        <Field label="筆記"><Textarea value={f.notes} onChange={set("notes")} /></Field>
        <Checkbox checked={f.verified} onCheckedChange={(verified) => setF((x) => ({ ...x, verified }))} label="我已對照原文核對書目" />
        <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
          <div className="flex gap-2">{source && <Button variant="danger" onClick={() => setDel(true)}><Trash2 />刪除</Button>}
            {source?.file_name && <Button variant="outline" asChild><a href={`/api/projects/${slug}/sources/${source.id}/file`} target="_blank" rel="noreferrer"><FileText />開啟原檔</a></Button>}</div>
          <Button type="submit" loading={save.isPending}>儲存</Button>
        </div>
      </form>
      <Confirm open={del} onOpenChange={setDel} title="刪除文獻" confirmLabel="永久刪除" onConfirm={() => remove.mutate()}>書目、全文索引與附檔會一併永久刪除，無法復原。仍被內文引用的文獻不能刪。</Confirm>
    </Dialog>
  )
}
