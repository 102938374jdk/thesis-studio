import { Plus, Trash2, Wand2 } from "lucide-react"
import { useState, type FormEvent, type ReactNode } from "react"
import { Link } from "react-router-dom"
import { Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Confirm, Dialog, Empty, Field, Input, Notice, Select, Textarea, type Tone } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"
import type { Analysis } from "@/lib/types"

interface JointRow {
  id: number; theme: string; analysis_id: number | null; quant_finding: string; code_id: number | null; qual_finding: string
  relation: string; meta_inference: string; analysis_title: string | null; code_name: string | null
  quotes: { id: number; quote: string; participant: string; title: string }[]
}
interface Deviant { id: number; joint_row_id: number | null; title: string; evidence: string; explanation: string; status: string }
interface Candidates {
  quant: { dataset_id: number; row: number; label: string; detail: string }[]
  qual: { transcript_id: number; title: string; detail: string }[]
  joint: { joint_row_id: number; theme: string; detail: string }[]
}
interface AutoResult { created: JointRow[]; unmatched_analyses: { id: number; title: string }[]; unmatched_codes: { id: number; name: string }[] }
type Code = { id: number; name: string }

const RELATIONS: [string, string, Tone][] = [
  ["undecided", "待判定", "neutral"], ["convergence", "一致", "ok"], ["complementarity", "互補", "brand"], ["divergence", "矛盾", "bad"], ["silence", "單方缺席", "warn"],
]
const STATUSES: [string, string][] = [["open", "追蹤中"], ["explained", "已解釋"], ["revised_theory", "已修正理論"]]

export default function Mixed() {
  return (
    <Page title="混合方法" sub="把量化發現與質性引述並排比對，判定關係並追蹤矛盾案例。">
      <div className="space-y-6"><Joint /><Deviants /></div>
    </Page>
  )
}

/** 失焦時儲存的多行欄位 */
function Editable({ value, label, onSave, rows = 4, required }: { value: string; label: string; onSave: (v: string) => void; rows?: number; required?: boolean }) {
  return (
    <Textarea key={value} defaultValue={value} aria-label={label} placeholder={label} rows={rows} className="min-h-0 text-[13px]"
      onBlur={(e) => {
        if (e.target.value === value) return
        if (required && !e.target.value.trim()) e.target.value = value
        else onSave(e.target.value)
      }} />
  )
}

function Joint() {
  const { slug } = useProject()
  const rows = useGet<JointRow[]>("/joint-rows")
  const analyses = useGet<Analysis[]>("/analyses")
  const codes = useGet<Code[]>("/codes")
  const [adding, setAdding] = useState(false)
  const [del, setDel] = useState<JointRow>()
  const patch = useSend<{ id: number; body: Partial<JointRow> }>((v) => ({ method: "PATCH", path: `/joint-rows/${v.id}`, body: v.body }))
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/joint-rows/${id}` }), { success: "已刪除" })
  const auto = useSend<void, AutoResult>(() => ({ method: "POST", path: "/joint-rows/auto" }),
    { success: (r) => (r.created.length ? `新增 ${r.created.length} 列草稿` : "沒有找到新的配對") })
  const actions = <>
    <Button variant="outline" loading={auto.isPending} onClick={() => auto.mutate()}><Wand2 />自動配對草稿</Button>
    <Button onClick={() => setAdding(true)}><Plus />新增列</Button>
  </>

  return (
    <Card>
      <CardTitle actions={actions} sub="欄位離開游標時自動儲存。自動配對只產生草稿，關係由你判定。">聯合展示表（Joint Display）</CardTitle>
      {auto.data && (auto.data.unmatched_analyses.length > 0 || auto.data.unmatched_codes.length > 0) && (
        <Notice tone="neutral" className="mb-3 break-words">
          {auto.data.unmatched_analyses.length > 0 && <p>未配對的分析：{auto.data.unmatched_analyses.map((a) => a.title).join("、")}</p>}
          {auto.data.unmatched_codes.length > 0 && <p>未配對的編碼：{auto.data.unmatched_codes.map((c) => c.name).join("、")}</p>}
        </Notice>
      )}
      <Load q={rows}>{(list) => !list.length ? (
        <Empty title="還沒有聯合展示列">
          先完成<Link className="text-brand underline" to={`/p/${slug}/quant`}>量化分析</Link>與<Link className="text-brand underline" to={`/p/${slug}/qual`}>質性編碼</Link>，再用「自動配對草稿」，或手動新增列。
        </Empty>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-[58rem] table-fixed border-collapse text-[13px] [&_td]:border-t [&_td]:border-line [&_td]:p-2 [&_td]:align-top [&_th]:p-2 [&_th]:text-left [&_th]:font-medium [&_th]:text-muted">
            <thead><tr><th className="w-36">主題</th><th>量化發現</th><th>質性發現與原話</th><th className="w-32">關係判定</th><th>統合推論</th><th className="w-12"><span className="sr-only">刪除</span></th></tr></thead>
            <tbody>{list.map((r) => {
              const save = (body: Partial<JointRow>) => patch.mutate({ id: r.id, body })
              const rel = RELATIONS.find((x) => x[0] === r.relation)
              return (
                <tr key={r.id}>
                  <td><Editable value={r.theme} label="主題" rows={2} required onSave={(theme) => save({ theme })} /></td>
                  <td className="space-y-1.5">
                    <Select aria-label="對應分析" value={r.analysis_id ?? ""} onChange={(e) => save({ analysis_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">未連結分析</option>{analyses.data?.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
                    </Select>
                    <Editable value={r.quant_finding} label="量化發現" onSave={(quant_finding) => save({ quant_finding })} />
                    {r.quant_finding.includes("*") && <p className="text-xs break-words text-muted"><Rich text={r.quant_finding} /></p>}
                  </td>
                  <td className="space-y-1.5">
                    <Select aria-label="對應編碼" value={r.code_id ?? ""} onChange={(e) => save({ code_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">未連結編碼</option>{codes.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </Select>
                    <Editable value={r.qual_finding} label="質性發現" onSave={(qual_finding) => save({ qual_finding })} />
                    {r.quotes.map((x) => <blockquote key={x.id} className="border-l-2 border-line pl-2 text-xs break-words text-muted">「{x.quote}」（{x.participant || x.title}）</blockquote>)}
                  </td>
                  <td className="space-y-1.5">
                    <Select aria-label="關係判定" value={r.relation} onChange={(e) => save({ relation: e.target.value })}>
                      {RELATIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </Select>
                    {rel && <Badge tone={rel[2]}>{rel[1]}</Badge>}
                  </td>
                  <td><Editable value={r.meta_inference} label="統合推論" rows={6} onSave={(meta_inference) => save({ meta_inference })} /></td>
                  <td><Button variant="ghost" size="icon" aria-label={`刪除「${r.theme}」`} onClick={() => setDel(r)}><Trash2 /></Button></td>
                </tr>
              )
            })}</tbody>
          </table>
        </div>
      )}</Load>
      <Dialog open={adding} onOpenChange={setAdding} title="新增聯合展示列">
        <AddForm label="主題" path="/joint-rows" field="theme" onDone={() => setAdding(false)} />
      </Dialog>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(undefined)} title="刪除聯合展示列" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        確定刪除「{del?.theme}」？
      </Confirm>
    </Card>
  )
}

function AddForm({ label, path, field, onDone }: { label: string; path: string; field: string; onDone: () => void }) {
  const [v, setV] = useState("")
  const add = useSend<void>(() => ({ method: "POST", path, body: { [field]: v.trim() } }), { success: "已新增", onSuccess: onDone })
  return (
    <form className="space-y-3" onSubmit={(e: FormEvent) => { e.preventDefault(); if (v.trim()) add.mutate() }}>
      <Field label={label}><Input autoFocus required value={v} onChange={(e) => setV(e.target.value)} /></Field>
      <div className="flex justify-end"><Button type="submit" loading={add.isPending}>新增</Button></div>
    </form>
  )
}

function Deviants() {
  const cases = useGet<Deviant[]>("/deviant-cases")
  const cand = useGet<Candidates>("/deviant-cases/candidates")
  const [adding, setAdding] = useState(false)
  const [del, setDel] = useState<Deviant>()
  const track = useSend<{ title: string; evidence: string; joint_row_id?: number }>((body) => ({ method: "POST", path: "/deviant-cases", body }), { success: "已加入追蹤" })
  const patch = useSend<{ id: number; body: Partial<Deviant> }>((v) => ({ method: "PATCH", path: `/deviant-cases/${v.id}`, body: v.body }))
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/deviant-cases/${id}` }), { success: "已刪除" })

  return (
    <Card>
      <CardTitle actions={<Button variant="outline" onClick={() => setAdding(true)}><Plus />新增案例</Button>} sub="不符合整體趨勢的個案，從候選加入追蹤，再記錄解釋或理論修正。">矛盾案例（Deviant Case）</CardTitle>
      <Load q={cases}>{(list) => (
        <div className="grid items-start gap-3 md:grid-cols-2 xl:grid-cols-4">
          <Column title="候選">
            <Load q={cand}>{(c) => {
              const all = [
                ...c.quant.map((x) => ({ source: "量化", title: x.label, detail: x.detail, joint_row_id: undefined as number | undefined })),
                ...c.qual.map((x) => ({ source: "質性", title: x.title, detail: x.detail, joint_row_id: undefined })),
                ...c.joint.map((x) => ({ source: "聯合展示", title: x.theme, detail: x.detail, joint_row_id: x.joint_row_id })),
              ].filter((x) => !list.some((d) => d.title === x.title && d.evidence === x.detail))
              if (!all.length) return <p className="text-[13px] text-muted">沒有新的候選。迴歸類分析的離群值、僅一人提及的編碼、判定為矛盾的列會出現在這裡。</p>
              return all.map((x, i) => (
                <article key={i} className="rounded-md border border-line bg-surface p-2.5 break-words">
                  <Badge>{x.source}</Badge>
                  <p className="mt-1 font-medium">{x.title}</p>
                  <p className="text-[13px] text-muted">{x.detail}</p>
                  <Button size="sm" variant="outline" className="mt-2" onClick={() => track.mutate({ title: x.title, evidence: x.detail, joint_row_id: x.joint_row_id })}>加入追蹤</Button>
                </article>
              ))
            }}</Load>
          </Column>
          {STATUSES.map(([status, label]) => {
            const mine = list.filter((d) => d.status === status)
            return (
              <Column key={status} title={`${label}（${mine.length}）`}>
                {mine.map((d) => {
                  const save = (body: Partial<Deviant>) => patch.mutate({ id: d.id, body })
                  return (
                    <article key={d.id} className="space-y-1.5 rounded-md border border-line bg-surface p-2.5">
                      <Editable value={d.title} label="案例標題" rows={2} required onSave={(title) => save({ title })} />
                      <Editable value={d.evidence} label="證據" rows={3} onSave={(evidence) => save({ evidence })} />
                      <Editable value={d.explanation} label="解釋或理論修正" rows={3} onSave={(explanation) => save({ explanation })} />
                      <div className="flex gap-1.5">
                        <Select aria-label="狀態" value={d.status} onChange={(e) => save({ status: e.target.value })}>{STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
                        <Button variant="ghost" size="icon" className="size-9" aria-label={`刪除「${d.title}」`} onClick={() => setDel(d)}><Trash2 /></Button>
                      </div>
                    </article>
                  )
                })}
                {!mine.length && <p className="text-[13px] text-muted">沒有案例</p>}
              </Column>
            )
          })}
        </div>
      )}</Load>
      <Dialog open={adding} onOpenChange={setAdding} title="新增矛盾案例">
        <AddForm label="案例標題" path="/deviant-cases" field="title" onDone={() => setAdding(false)} />
      </Dialog>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(undefined)} title="刪除矛盾案例" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        確定刪除「{del?.title}」？
      </Confirm>
    </Card>
  )
}

function Column({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-md bg-sunken p-2">
      <h3 className="mb-2 px-0.5 text-[13px] font-semibold">{title}</h3>
      <div className="max-h-[32rem] space-y-2 overflow-y-auto">{children}</div>
    </section>
  )
}
