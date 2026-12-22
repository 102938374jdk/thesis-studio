import { useState } from "react"
import { toast } from "sonner"
import { Button, Checkbox, Dialog, Field, Input, Notice, Select, Textarea } from "@/components/ui"
import { request, useProject, useSend } from "@/lib/api"
import { SOURCES, type Attributes } from "./util"

interface Hit { start: number; end: number; text: string; type: string; replacement: string }
interface Preview { masked: string; hits: Hit[]; notice: string }
type Term = { term: string; replacement: string }

const key = (h: Hit) => `${h.type}|${h.text}`

async function readText(file: File) {
  const buf = await file.arrayBuffer()
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buf)
  } catch {
    return new TextDecoder("big5").decode(buf)
  }
}

export function ImportDialog({ open, onOpenChange, onSaved }: { open: boolean; onOpenChange: (o: boolean) => void; onSaved: (id: number) => void }) {
  const [step, setStep] = useState(1)
  const [title, setTitle] = useState("")
  const [participant, setParticipant] = useState("")
  const [attrs, setAttrs] = useState<Attributes>({ kind: "interview", date: "" })
  const [reading, setReading] = useState(false)
  const { base } = useProject()
  const [text, setText] = useState("")
  const [terms, setTerms] = useState<Term[]>([])
  const [term, setTerm] = useState<Term>({ term: "", replacement: "" })
  const [preview, setPreview] = useState<Preview | null>(null)
  const [off, setOff] = useState<Set<string>>(new Set())
  const [renamed, setRenamed] = useState<Record<string, string>>({})
  const [checked, setChecked] = useState(false)

  const run = useSend<Term[], Preview>((custom) => ({ method: "POST", path: "/deidentify/preview", body: { text, custom_terms: custom } }),
    { onSuccess: (p, custom) => { setPreview(p); setTerms(custom); setChecked(false); setStep(2) } })

  const chars = Array.from(text)
  const parts: { text: string; hit?: Hit }[] = []
  let pos = 0
  for (const h of preview?.hits ?? []) {
    parts.push({ text: chars.slice(pos, h.start).join("") }, { text: h.text, hit: h })
    pos = h.end
  }
  parts.push({ text: chars.slice(pos).join("") })
  const rep = (h: Hit) => renamed[key(h)] ?? h.replacement
  const masked = parts.map((p) => (p.hit && !off.has(key(p.hit)) ? rep(p.hit) : p.text)).join("")
  const groups = [...new Map((preview?.hits ?? []).map((h) => [key(h), h])).values()]

  const save = useSend<void, { id: number }>(() => ({ method: "POST", path: "/transcripts", body: { title, participant, text: masked, attributes: attrs, deid_confirmed: checked } }), {
    success: "逐字稿已儲存",
    onSuccess: (d) => {
      setStep(1); setTitle(""); setParticipant(""); setAttrs({ kind: "interview", date: "" }); setText(""); setTerms([]); setPreview(null); setOff(new Set()); setRenamed({}); setChecked(false)
      onOpenChange(false); onSaved(d.id)
    },
  })
  const change = (fn: () => void) => { fn(); setChecked(false) }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={step === 1 ? "匯入逐字稿（1／3）" : step === 2 ? "去識別化預覽（2／3）" : "確認並儲存（3／3）"} wide>
      {step === 1 && (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="標題"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <Field label="受訪者代號"><Input value={participant} onChange={(e) => setParticipant(e.target.value)} placeholder="例：T01" /></Field>
            <Field label="這是什麼資料？"><Select value={attrs.kind} onChange={(e) => setAttrs({ ...attrs, kind: e.target.value })}>
              {Object.entries(SOURCES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Select></Field>
            <Field label="日期（選填）"><Input type="date" value={attrs.date} onChange={(e) => setAttrs({ ...attrs, date: e.target.value })} /></Field>
          </div>
          <Field label="選擇 Word 或文字檔" hint={reading ? "讀取中…" : ".docx 或 .txt；讀進來後還不會儲存"}>
            <Input type="file" accept=".docx,.txt,text/plain" className="py-1.5" onChange={async (e) => {
              const f = e.target.files?.[0]
              if (!f) return
              setReading(true)
              try {
                if (/\.docx$/i.test(f.name)) {
                  const body = new FormData()
                  body.append("file", f)
                  setText((await request<{ text: string }>("POST", `${base}/transcripts/read-file`, body)).text)
                } else setText((await readText(f)).replace(/\r\n?/g, "\n"))
                if (!title) setTitle(f.name.replace(/\.(txt|docx)$/i, ""))
              } catch (err) { toast.error((err as Error).message) } finally { setReading(false) }
            }} />
          </Field>
          <Field label="或貼上文字"><Textarea className="min-h-52" value={text} onChange={(e) => setText(e.target.value.replace(/\r\n?/g, "\n"))} /></Field>
          <div className="flex justify-end">
            <Button disabled={!title.trim() || !text.trim()} loading={run.isPending} onClick={() => { setOff(new Set()); setRenamed({}); run.mutate(terms) }}>下一步</Button>
          </div>
        </div>
      )}
      {step === 2 && preview && (
        <div className="space-y-3">
          <Notice>{preview.notice}</Notice>
          <div className="max-h-64 overflow-y-auto rounded-md border border-line p-3 leading-loose break-words whitespace-pre-wrap">
            {parts.map((p, i) => !p.hit ? <span key={i}>{p.text}</span> : off.has(key(p.hit))
              ? <span key={i} className="border-b border-dashed border-muted">{p.text}</span>
              : <mark key={i} className="rounded bg-mark-soft px-0.5 text-mark"><del className="opacity-70">{p.text}</del> {rep(p.hit)}</mark>)}
          </div>
          <div className="max-h-56 space-y-2 overflow-y-auto">
            {groups.length === 0 && <p className="text-muted">沒有偵測到可識別資訊，仍請自行檢查。</p>}
            {groups.map((h) => (
              <div key={key(h)} className="flex flex-wrap items-center gap-2">
                <span className="min-w-40 flex-1 break-all">
                  <Checkbox checked={!off.has(key(h))} label={`${h.type}：${h.text}`}
                    onCheckedChange={(c) => change(() => setOff((s) => { const n = new Set(s); if (c) n.delete(key(h)); else n.add(key(h)); return n }))} />
                </span>
                <Input aria-label={`${h.text} 的代稱`} className="w-40" disabled={off.has(key(h))} value={rep(h)}
                  onChange={(e) => change(() => setRenamed((r) => ({ ...r, [key(h)]: e.target.value })))} />
              </div>
            ))}
          </div>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => {
            e.preventDefault()
            if (!term.term.trim()) return
            run.mutate([...terms.filter((t) => t.term !== term.term), term])
            setTerm({ term: "", replacement: "" })
          }}>
            <Field label="自訂詞"><Input value={term.term} onChange={(e) => setTerm({ ...term, term: e.target.value })} /></Field>
            <Field label="代稱（可空）"><Input value={term.replacement} onChange={(e) => setTerm({ ...term, replacement: e.target.value })} /></Field>
            <Button type="submit" variant="outline" loading={run.isPending}>加入遮罩</Button>
          </form>
          {terms.length > 0 && <div className="flex flex-wrap gap-2">{terms.map((t) => (
            <Button key={t.term} size="sm" variant="outline" onClick={() => run.mutate(terms.filter((x) => x !== t))}>移除「{t.term}」</Button>
          ))}</div>}
          <div className="flex justify-between">
            <Button variant="outline" onClick={() => setStep(1)}>上一步</Button>
            <Button onClick={() => setStep(3)}>下一步</Button>
          </div>
        </div>
      )}
      {step === 3 && (
        <div className="space-y-3">
          <p className="text-muted">以下是實際會儲存的內容，原文不會保存。</p>
          <div className="max-h-72 overflow-y-auto rounded-md border border-line p-3 leading-loose break-words whitespace-pre-wrap">{masked}</div>
          <Checkbox checked={checked} onCheckedChange={setChecked} label="我已逐字檢查" />
          <div className="flex justify-between">
            <Button variant="outline" onClick={() => setStep(2)}>上一步</Button>
            <Button disabled={!checked} loading={save.isPending} onClick={() => save.mutate()}>儲存逐字稿</Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
