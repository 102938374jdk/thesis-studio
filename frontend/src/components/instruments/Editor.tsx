import { ArrowDown, ArrowUp, Trash2 } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { Badge, Button, Card, CardTitle, Checkbox, Confirm, Field, Input, Select, Textarea } from "@/components/ui"
import { useSend } from "@/lib/api"
import { lines, PHASES, type Instrument, type Item, type Spec } from "./util"

export function SpecForm({ inst }: { inst: Instrument }) {
  const [name, setName] = useState(inst.name)
  const [spec, setSpec] = useState<Spec>(inst.spec)
  const save = useSend<void>(() => ({ method: "PATCH", path: `/instruments/${inst.id}`, body: { name, spec } }), { success: "設定已儲存" })
  const dims = spec.dimensions ?? []
  const setDim = (i: number, patch: object) => setSpec({ ...spec, dimensions: dims.map((d, j) => (j === i ? { ...d, ...patch } : d)) })
  const questions = Array.isArray(spec.questions) ? spec.questions.join("\n") : spec.questions ?? ""
  const points = spec.points ?? 5
  return (
    <Card>
      <CardTitle actions={<Button size="sm" loading={save.isPending} disabled={!name.trim()} onClick={() => save.mutate()}>儲存設定</Button>}
        sub={inst.kind === "scale" ? "產生草稿依構面的操作型定義" : "產生草稿依主題與研究問題"}>設定</CardTitle>
      <div className="space-y-3">
        <Field label="名稱"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        {inst.kind === "scale" ? <>
          <Field label="量尺點數"><Input type="number" min={2} max={10} className="w-28" value={points} onChange={(e) => setSpec({ ...spec, points: Number(e.target.value) })} /></Field>
          <Field label="選項標籤" hint={`每行一個，需剛好 ${points} 個；否則匯出用數字`}>
            <Textarea value={(spec.labels ?? []).join("\n")} onChange={(e) => setSpec({ ...spec, labels: e.target.value.split("\n") })} />
          </Field>
          {dims.map((d, i) => (
            <div key={i} className="grid gap-2 border-t border-line pt-3 sm:grid-cols-[12rem_minmax(0,1fr)_auto]">
              <Input aria-label={`構面 ${i + 1} 名稱`} placeholder="構面名稱" value={d.name} onChange={(e) => setDim(i, { name: e.target.value })} />
              <Textarea aria-label={`構面 ${i + 1} 操作型定義`} placeholder="操作型定義" className="min-h-16" value={d.definition} onChange={(e) => setDim(i, { definition: e.target.value })} />
              <Button size="icon" variant="ghost" aria-label="移除構面" onClick={() => setSpec({ ...spec, dimensions: dims.filter((_, j) => j !== i) })}><Trash2 /></Button>
            </div>
          ))}
          <Button size="sm" variant="outline" onClick={() => setSpec({ ...spec, dimensions: [...dims, { name: "", definition: "" }] })}>新增構面</Button>
        </> : <>
          <Field label="訪談主題"><Input value={spec.topic ?? ""} onChange={(e) => setSpec({ ...spec, topic: e.target.value })} /></Field>
          <Field label="訪談對象"><Input value={spec.population ?? ""} onChange={(e) => setSpec({ ...spec, population: e.target.value })} /></Field>
          <Field label="研究問題" hint="每行一個"><Textarea value={questions} onChange={(e) => setSpec({ ...spec, questions: e.target.value.split("\n") })} /></Field>
        </>}
      </div>
    </Card>
  )
}

type Draft = Omit<Item, "id" | "position"> & { pick: boolean }

export function Items({ inst }: { inst: Instrument }) {
  const interview = inst.kind === "interview"
  const [drafts, setDrafts] = useState<{ provider: string; items: Draft[] } | null>(null)
  const [per, setPer] = useState(5)
  const [rev, setRev] = useState(1)
  const [del, setDel] = useState<Item | null>(null)
  const [text, setText] = useState("")
  const [dim, setDim] = useState("")
  const [adding, setAdding] = useState(false)
  const dims = interview ? PHASES : (inst.spec.dimensions ?? []).map((d) => d.name).filter(Boolean)

  const generate = useSend<void, { provider: string; items: Omit<Draft, "pick">[] }>(
    () => ({ method: "POST", path: `/instruments/${inst.id}/generate`, body: { per_dimension: per, reversed_per_dimension: rev } }),
    { onSuccess: (d) => setDrafts({ provider: d.provider, items: d.items.map((x) => ({ ...x, pick: false })) }) })
  const add = useSend<Omit<Draft, "pick">>((body) => ({ method: "POST", path: `/instruments/${inst.id}/items`, body }))
  const patch = useSend<Partial<Item> & { id: number }>(({ id, ...body }) => ({ method: "PATCH", path: `/instrument-items/${id}`, body }))
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/instrument-items/${id}` }), { success: "已刪除題項" })
  const reorder = useSend<number[]>((ids) => ({ method: "POST", path: `/instruments/${inst.id}/reorder`, body: { ids } }))
  const move = (i: number, d: number) => {
    const ids = inst.items.map((x) => x.id)
    ;[ids[i], ids[i + d]] = [ids[i + d], ids[i]]
    reorder.mutate(ids)
  }
  const picked = drafts?.items.filter((d) => d.pick) ?? []
  async function addPicked() {
    setAdding(true)
    let left = drafts!.items
    try {
      for (const d of picked) {
        const { pick: _, ...body } = d
        await add.mutateAsync(body)
        left = left.filter((x) => x !== d)
        setDrafts({ provider: drafts!.provider, items: left })
      }
      toast.success(`已加入 ${picked.length} 題`)
    } catch { /* 錯誤訊息由全域提示顯示 */ }
    setAdding(false)
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardTitle sub="草稿不會自動存入，勾選後才加入">產生{interview ? "大綱" : "題項"}草稿</CardTitle>
        <div className="flex flex-wrap items-end gap-3">
          {!interview && <>
            <Field label="每構面題數"><Input type="number" min={1} max={20} className="w-24" value={per} onChange={(e) => setPer(Number(e.target.value))} /></Field>
            <Field label="其中反向題"><Input type="number" min={0} max={per} className="w-24" value={rev} onChange={(e) => setRev(Number(e.target.value))} /></Field>
          </>}
          <Button loading={generate.isPending} onClick={() => generate.mutate()}>產生草稿</Button>
        </div>
        {drafts && (
          <div className="mt-3 space-y-2">
            <p className="text-[13px] text-muted">來源：{drafts.provider}。請依研究脈絡修改用語。</p>
            {drafts.items.length === 0 && <p className="text-muted">沒有可加入的新題項。</p>}
            {drafts.items.map((d, i) => (
              <div key={i} className="border-t border-line pt-2">
                <Checkbox checked={d.pick} onCheckedChange={(pick) => setDrafts({ ...drafts, items: drafts.items.map((x, j) => (j === i ? { ...x, pick } : x)) })}
                  label={<><Badge className="mr-1.5">{d.dimension}</Badge>{d.text}{d.reversed && <Badge tone="warn" className="ml-1.5">反向題</Badge>}
                    {d.probes.length > 0 && <span className="block text-[13px] text-muted">追問：{d.probes.join("／")}</span>}</>} />
              </div>
            ))}
            {drafts.items.length > 0 && <div className="flex flex-wrap gap-2 pt-1">
              <Button size="sm" disabled={!picked.length} loading={adding} onClick={addPicked}>加入勾選（{picked.length}）</Button>
              <Button size="sm" variant="outline" onClick={() => setDrafts({ ...drafts, items: drafts.items.map((x) => ({ ...x, pick: true })) })}>全選</Button>
              <Button size="sm" variant="ghost" onClick={() => setDrafts(null)}>關閉草稿</Button>
            </div>}
          </div>
        )}
      </Card>

      <Card>
        <CardTitle sub="離開欄位即儲存">{interview ? "訪談題目" : "題項"}（{inst.items.length}）</CardTitle>
        {inst.items.map((it, i) => (
          <div key={it.id} className="flex flex-wrap items-start gap-2 border-t border-line py-3">
            <span className="w-6 pt-2 tabular-nums text-muted">{i + 1}</span>
            <div className="min-w-0 flex-1 basis-56 space-y-2">
              <Textarea key={it.text} aria-label={`第 ${i + 1} 題內容`} className="min-h-16" defaultValue={it.text}
                onBlur={(e) => e.target.value !== it.text && patch.mutate({ id: it.id, text: e.target.value })} />
              {interview && <Textarea key={it.probes.join("\n")} aria-label={`第 ${i + 1} 題追問`} placeholder="追問（每行一個）" className="min-h-16" defaultValue={it.probes.join("\n")}
                onBlur={(e) => e.target.value !== it.probes.join("\n") && patch.mutate({ id: it.id, probes: lines(e.target.value) })} />}
              <div className="flex flex-wrap items-center gap-3">
                <Select aria-label={interview ? "階段" : "構面"} className="w-40" value={it.dimension} onChange={(e) => patch.mutate({ id: it.id, dimension: e.target.value })}>
                  {[...new Set(["", it.dimension, ...dims])].map((d) => <option key={d} value={d}>{d || "未分類"}</option>)}
                </Select>
                {!interview && <Checkbox checked={it.reversed} onCheckedChange={(reversed) => patch.mutate({ id: it.id, reversed })} label="反向題" />}
              </div>
            </div>
            <div className="ml-auto flex gap-1">
              <Button size="icon" variant="ghost" aria-label="上移" disabled={i === 0 || reorder.isPending} onClick={() => move(i, -1)}><ArrowUp /></Button>
              <Button size="icon" variant="ghost" aria-label="下移" disabled={i === inst.items.length - 1 || reorder.isPending} onClick={() => move(i, 1)}><ArrowDown /></Button>
              <Button size="icon" variant="ghost" aria-label="刪除題項" onClick={() => setDel(it)}><Trash2 /></Button>
            </div>
          </div>
        ))}
        <form className="flex flex-wrap gap-2 border-t border-line pt-3" onSubmit={(e) => {
          e.preventDefault()
          add.mutate({ dimension: dim, text, reversed: false, probes: [] }, { onSuccess: () => setText("") })
        }}>
          <Select aria-label="新題目的分類" className="w-32" value={dim} onChange={(e) => setDim(e.target.value)}>
            <option value="">未分類</option>{dims.map((d) => <option key={d}>{d}</option>)}
          </Select>
          <Input aria-label="新題目" className="min-w-0 flex-1 basis-48" placeholder="手動新增一題" value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="outline" disabled={!text.trim()}>新增</Button>
        </form>
      </Card>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除題項" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        「{del?.text}」及其專家評分會一併刪除。
      </Confirm>
    </div>
  )
}
