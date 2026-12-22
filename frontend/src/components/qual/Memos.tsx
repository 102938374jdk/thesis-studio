import { Download, Pencil, Trash2 } from "lucide-react"
import { useState } from "react"
import { Load } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Confirm, Dialog, Empty, Field, Input, Select, Textarea } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"
import type { Code, TranscriptRow } from "./util"

interface Memo { id: number; kind: string; date: string; title: string; text: string; transcript_id: number | null; code_id: number | null; transcript_title: string | null; code_name: string | null }
type Draft = Pick<Memo, "kind" | "date" | "title" | "text" | "transcript_id" | "code_id"> & { id?: number }

const KINDS: Record<string, [string, string]> = {
  memo: ["分析備忘", "突然想到的解釋、編碼之間的關係"], reflection: ["研究省思", "我的立場或經驗會不會影響判斷"],
  decision: ["決定紀錄", "為什麼合併、刪除或改名某個編碼"], member_check: ["受訪者確認", "誰、哪天看過、有沒有要改"], peer: ["同儕討論", "和同學或老師討論了什麼"],
}
const today = () => new Date().toLocaleDateString("sv-SE")

export function Memos({ codes, transcripts }: { codes: Code[]; transcripts: TranscriptRow[] }) {
  const { base } = useProject()
  const q = useGet<Memo[]>("/memos")
  const [draft, setDraft] = useState<Draft | null>(null)
  const [del, setDel] = useState<Memo | null>(null)
  const save = useSend<Draft>(({ id, ...body }) => ({ method: id ? "PUT" : "POST", path: id ? `/memos/${id}` : "/memos", body }), { success: "已儲存", onSuccess: () => setDraft(null) })
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/memos/${id}` }), { success: "已刪除" })
  const add = () => setDraft({ kind: "memo", date: today(), title: "", text: "", transcript_id: null, code_id: null })
  const num = (v: string) => (v ? Number(v) : null)
  return (
    <Card>
      <CardTitle sub="邊分析邊記，寫第三章「研究信實度」時就有依據。" actions={<>
        {!!q.data?.length && <Button asChild size="sm" variant="outline"><a href={`/api${base}/qual/export/memos`}><Download />匯出 Word</a></Button>}
        <Button size="sm" onClick={add}>寫一則</Button>
      </>}>研究手札</CardTitle>
      <Load q={q}>{(list) => !list.length ? <Empty title="還沒有手札" action={<Button onClick={add}>寫一則</Button>}>幾句話就好，重點是當下記下來。</Empty> : (
        <ul>{list.map((m) => (
          <li key={m.id} className="flex items-start gap-1 border-t border-line py-2.5">
            <div className="min-w-0 flex-1 break-words">
              <p className="flex flex-wrap items-center gap-2"><Badge>{KINDS[m.kind]?.[0]}</Badge><span className="font-medium">{m.title}</span><span className="text-[13px] text-muted">{[m.date, m.transcript_title, m.code_name].filter(Boolean).join("／")}</span></p>
              {m.text && <p className="mt-1 whitespace-pre-wrap">{m.text}</p>}
            </div>
            <Button size="icon" variant="ghost" aria-label={`編輯 ${m.title}`} onClick={() => setDraft({ id: m.id, kind: m.kind, date: m.date, title: m.title, text: m.text, transcript_id: m.transcript_id, code_id: m.code_id })}><Pencil /></Button>
            <Button size="icon" variant="ghost" aria-label={`刪除 ${m.title}`} onClick={() => setDel(m)}><Trash2 /></Button>
          </li>
        ))}</ul>
      )}</Load>
      <Dialog open={!!draft} onOpenChange={(o) => !o && setDraft(null)} title={draft?.id ? "編輯手札" : "寫手札"}>
        {draft && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(draft) }}>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="類型" hint={KINDS[draft.kind]?.[1]}><Select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })}>{Object.entries(KINDS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
              <Field label="日期"><Input type="date" value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} /></Field>
            </div>
            <Field label="標題"><Input required value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
            <Field label="內容"><Textarea className="min-h-36" value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="和哪份資料有關（選填）"><Select value={draft.transcript_id ?? ""} onChange={(e) => setDraft({ ...draft, transcript_id: num(e.target.value) })}><option value="">不指定</option>{transcripts.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</Select></Field>
              <Field label="和哪個編碼有關（選填）"><Select value={draft.code_id ?? ""} onChange={(e) => setDraft({ ...draft, code_id: num(e.target.value) })}><option value="">不指定</option>{codes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
            </div>
            <div className="flex justify-end"><Button type="submit" loading={save.isPending}>儲存</Button></div>
          </form>
        )}
      </Dialog>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除手札" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>「{del?.title}」會永久刪除。</Confirm>
    </Card>
  )
}
