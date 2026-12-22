import { useMemo, useState } from "react"
import { useNavigate } from "react-router-dom"
import { Load, Page } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Confirm, Empty, Field, Notice, Select, type Tone } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"
import { showCites } from "@/lib/blocks"
import type { Chapter, Revision, Section, Source } from "@/lib/types"
import { cn } from "@/lib/utils"

interface Persona { id: string; name: string; description: string }
interface Review { id: number; persona: string; section_id: number; block_id: number | null; severity: string; comment: string; suggestion: string; origin: string; status: string }
const SEVERITY: Record<string, [string, Tone]> = { major: ["重大", "bad"], minor: ["次要", "warn"], praise: ["肯定", "ok"] }
const STATUS: Record<string, string> = { open: "未處理", resolved: "已解決", dismissed: "不採用" }

function Results({ sid, personas }: { sid: number; personas: Persona[] }) {
  const { slug } = useProject()
  const go = useNavigate()
  const section = useGet<Section>(`/sections/${sid}`)
  const reviews = useGet<Review[]>(`/reviews?section_id=${sid}`)
  const sources = useGet<Source[]>("/sources")
  const byId = useMemo(() => new Map(sources.data?.map((s) => [s.id, s])), [sources.data])
  const [status, setStatus] = useState("open")
  const [severity, setSeverity] = useState("")
  const [persona, setPersona] = useState("")
  const [del, setDel] = useState<Review | null>(null)
  const patch = useSend<{ id: number; status: string }>((v) => ({ method: "PATCH", path: `/reviews/${v.id}`, body: { status: v.status } }))
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/reviews/${id}` }), { success: "已刪除批註" })
  const apply = useSend<Review, Revision>((r) => ({ method: "POST", path: `/reviews/${r.id}/apply` }), {
    success: "已產生修訂，請比對後決定是否採納",
    onSuccess: (_, r) => go(`/p/${slug}/writing?section=${r.section_id}${r.block_id ? `&block=${r.block_id}` : ""}`),
  })
  const name = (id: string) => personas.find((p) => p.id === id)?.name ?? id

  return (
    <Load q={section}>{(s) => <Load q={reviews}>{(all) => {
      if (!all.length) return <Empty title="本節還沒有批註">選擇口委後按「執行審查」。</Empty>
      const list = all.filter((r) => (!status || r.status === status) && (!severity || r.severity === severity) && (!persona || r.persona === persona))
      const groups = [{ id: null as number | null, text: "", locked: 0, title: "整節意見" }, ...s.blocks.map((b, i) => ({ id: b.id, text: b.type === "analysis" ? "（分析表格）" : b.text, locked: b.locked, title: `第 ${i + 1} 段` }))]
      return (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-3">
            <Field label="狀態"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">全部</option>{Object.entries(STATUS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
            <Field label="嚴重度"><Select value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="">全部</option>{Object.entries(SEVERITY).map(([v, [l]]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
            <Field label="口委"><Select value={persona} onChange={(e) => setPersona(e.target.value)}><option value="">全部</option>{personas.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
          </div>
          {!list.length && <p className="text-muted">沒有符合篩選條件的批註。</p>}
          {groups.map((g) => {
            const mine = list.filter((r) => (r.block_id && s.blocks.some((b) => b.id === r.block_id) ? r.block_id : null) === g.id)
            if (!mine.length) return null
            return (
              <Card key={g.id ?? "all"}>
                <CardTitle actions={g.locked ? <Badge>已鎖定</Badge> : undefined}>{g.title}</CardTitle>
                {g.text && <p className="mb-3 rounded-md bg-sunken p-3 font-manuscript text-base leading-loose break-words whitespace-pre-wrap">{sources.data ? showCites(g.text, byId) : g.text}</p>}
                {mine.map((r) => (
                  <div key={r.id} className={cn("space-y-1.5 border-t border-line py-3", r.status !== "open" && "text-muted")}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{name(r.persona)}</span>
                      <Badge tone={SEVERITY[r.severity]?.[1]}>{SEVERITY[r.severity]?.[0] ?? r.severity}</Badge>
                      <Badge>{r.origin === "ai" ? "AI" : "規則檢查"}</Badge>
                      <Select aria-label="批註狀態" className="ml-auto h-7.5 w-28" value={r.status} onChange={(e) => patch.mutate({ id: r.id, status: e.target.value })}>
                        {Object.entries(STATUS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </Select>
                    </div>
                    <p className="break-words">{r.comment}</p>
                    {r.suggestion && <p className="text-[13px] break-words text-muted">建議：{r.suggestion}</p>}
                    <div className="flex flex-wrap gap-2">
                      {r.suggestion && r.severity !== "praise" && <Button size="sm" disabled={!!g.locked || apply.isPending} loading={apply.isPending && apply.variables?.id === r.id} onClick={() => apply.mutate(r)}>產生修訂</Button>}
                      <Button size="sm" variant="ghost" onClick={() => setDel(r)}>刪除</Button>
                    </div>
                  </div>
                ))}
              </Card>
            )
          })}
          <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除批註" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>這則批註會永久刪除。</Confirm>
        </div>
      )
    }}</Load>}</Load>
  )
}

export default function Reviews() {
  const outline = useGet<Chapter[]>("/outline")
  const personas = useGet<Persona[]>("/personas")
  const [picked, setPicked] = useState<number | null>(null)
  const [off, setOff] = useState<string[]>([])
  const sections = outline.data?.flatMap((c) => c.sections) ?? []
  const sid = sections.find((s) => s.id === picked)?.id ?? (sections.find((s) => s.blocks > 0) ?? sections[0])?.id
  const chosen = (personas.data ?? []).filter((p) => !off.includes(p.id)).map((p) => p.id)
  const run = useSend<void, { provider: string; reviews: Review[] }>(() => ({ method: "POST", path: "/reviews/run", body: { section_id: sid, personas: chosen } }),
    { success: (d) => `完成，共 ${d.reviews.length} 則${d.provider === "offline" ? "（規則檢查）" : ""}` })
  const empty = sections.find((s) => s.id === sid)?.blocks === 0

  return (
    <Page title="口試模擬" sub="以不同口委角度逐段檢查章節。">
      <Load q={outline}>{(chapters) => <Load q={personas}>{(ps) => !sid ? <Empty title="還沒有章節">先到寫作頁建立章節。</Empty> : (
        <div className="space-y-4">
          <Card>
            <Field label="章節"><Select value={sid} onChange={(e) => setPicked(Number(e.target.value))}>
              {chapters.map((c) => <optgroup key={c.id} label={`第${c.number}章 ${c.title}`}>
                {c.sections.map((s) => <option key={s.id} value={s.id}>{c.number}.{s.number} {s.title}（{s.blocks} 段）</option>)}
              </optgroup>)}
            </Select></Field>
            <fieldset className="my-3 grid gap-2 sm:grid-cols-2">
              <legend className="mb-1 text-[13px] font-medium">口委</legend>
              {ps.map((p) => <Checkbox key={p.id} checked={!off.includes(p.id)} onCheckedChange={(c) => setOff(c ? off.filter((x) => x !== p.id) : [...off, p.id])}
                label={<><span className="font-medium">{p.name}</span><span className="block text-[13px] text-muted">{p.description}</span></>} />)}
            </fieldset>
            {empty && <Notice className="mb-3">本節沒有內文，請先撰寫。</Notice>}
            <Button disabled={!chosen.length || empty} loading={run.isPending} onClick={() => run.mutate()}>執行審查</Button>
            <span className="ml-2 text-[13px] text-muted">同一口委的未處理舊批註會被取代。</span>
          </Card>
          <Results key={sid} sid={sid} personas={ps} />
        </div>
      )}</Load>}</Load>
    </Page>
  )
}
