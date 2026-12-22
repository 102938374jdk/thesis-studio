import { useState } from "react"
import { Load } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Confirm, Empty, Field, Input, Notice, Table } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { Instrument } from "./util"

interface Result {
  experts: string[]; n_experts: number; threshold: number; note: string; s_cvi_ave: number | null; s_cvi_ua: number | null
  items: { item_id: number; position: number; text: string; dimension: string; scores: Record<string, number>; i_cvi: number | null; kappa: number | null; decision: string | null }[]
}
const f2 = (n: number | null) => (n === null ? "—" : n.toFixed(2))

export function Cvi({ inst }: { inst: Instrument }) {
  const q = useGet<Result>(`/instruments/${inst.id}/cvi`)
  const [expert, setExpert] = useState("")
  const [scores, setScores] = useState<Record<number, number>>({})
  const [del, setDel] = useState<string | null>(null)
  const ratings = inst.items.filter((i) => scores[i.id]).map((i) => ({ item_id: i.id, score: scores[i.id] }))
  const save = useSend<void>(() => ({ method: "POST", path: `/instruments/${inst.id}/cvi/ratings`, body: { expert: expert.trim(), ratings } }), { success: "評分已儲存" })
  const remove = useSend<string>((name) => ({ method: "DELETE", path: `/instruments/${inst.id}/cvi/experts/${encodeURIComponent(name)}` }),
    { success: "已刪除專家評分", onSuccess: () => { setExpert(""); setScores({}) } })
  const load = (name: string, d: Result) => {
    setExpert(name)
    setScores(Object.fromEntries(d.items.filter((i) => i.scores[name]).map((i) => [i.item_id, i.scores[name]])))
  }
  if (!inst.items.length) return <Empty title="還沒有題項">先新增題項，再輸入專家評分。</Empty>
  return (
    <Load q={q}>{(d) => (
      <div className="space-y-4">
        <Card>
          <CardTitle sub="1＝不相關，2＝需大幅修改，3＝小幅修改，4＝非常相關">專家評分</CardTitle>
          {d.experts.length > 0 && <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-[13px] text-muted">已評分：</span>
            {d.experts.map((e) => <Button key={e} size="sm" variant={e === expert ? "default" : "outline"} onClick={() => load(e, d)}>{e}</Button>)}
            <Button size="sm" variant="ghost" onClick={() => { setExpert(""); setScores({}) }}>新的專家</Button>
          </div>}
          <Field label="專家代號"><Input className="max-w-60" value={expert} onChange={(e) => setExpert(e.target.value)} placeholder="例：E1" /></Field>
          <div className="mt-3">
            {inst.items.map((it, i) => (
              <div key={it.id} role="radiogroup" aria-label={`第 ${i + 1} 題評分`} className="flex flex-wrap items-center gap-2 border-t border-line py-2">
                <p className="min-w-0 flex-1 basis-56">{i + 1}. {it.text}</p>
                <div className="flex gap-1">
                  {[1, 2, 3, 4].map((n) => (
                    <label key={n} className={cn("grid size-8 cursor-pointer place-items-center rounded-md border border-line has-focus-visible:outline-2", scores[it.id] === n && "border-brand bg-brand text-white")}>
                      <input type="radio" className="sr-only" name={`cvi-${it.id}`} checked={scores[it.id] === n} onChange={() => setScores({ ...scores, [it.id]: n })} />{n}
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2 pt-2">
            <Button disabled={!expert.trim() || !ratings.length} loading={save.isPending} onClick={() => save.mutate()}>儲存評分（{ratings.length}／{inst.items.length}）</Button>
            {d.experts.includes(expert) && <Button variant="danger" onClick={() => setDel(expert)}>刪除此專家</Button>}
          </div>
        </Card>
        <Card>
          <CardTitle sub={`專家 ${d.n_experts} 位，I-CVI 保留門檻 ${f2(d.threshold)}`}>效度結果</CardTitle>
          {!d.n_experts ? <p className="text-muted">尚無評分。</p> : <>
            <div className="mb-3 flex flex-wrap gap-x-6 gap-y-1">
              <p>S-CVI/Ave：<strong className="tabular-nums">{f2(d.s_cvi_ave)}</strong></p>
              <p>S-CVI/UA：<strong className="tabular-nums">{f2(d.s_cvi_ua)}</strong></p>
            </div>
            <Table>
              <thead><tr><th>題號</th><th>題目</th>{d.experts.map((e) => <th key={e}>{e}</th>)}<th>I-CVI</th><th>kappa*</th><th>判定</th></tr></thead>
              <tbody>{d.items.map((r, i) => (
                <tr key={r.item_id}>
                  <td>{i + 1}</td><td className="min-w-52">{r.text}</td>
                  {d.experts.map((e) => <td key={e} className="tabular-nums">{r.scores[e] ?? "—"}</td>)}
                  <td className="tabular-nums">{f2(r.i_cvi)}</td><td className="tabular-nums">{f2(r.kappa)}</td>
                  <td>{r.decision ? <Badge tone={r.decision === "保留" ? "ok" : r.decision === "修改" ? "warn" : "bad"}>{r.decision}</Badge> : "—"}</td>
                </tr>
              ))}</tbody>
            </Table>
          </>}
          <Notice tone="neutral" className="mt-3">{d.note}</Notice>
        </Card>
        <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除專家評分" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del)}>
          刪除「{del}」在本量表的全部評分。
        </Confirm>
      </div>
    )}</Load>
  )
}
