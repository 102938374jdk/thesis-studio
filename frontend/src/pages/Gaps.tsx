import { useMemo, useState } from "react"
import { GraphView, type Layer } from "@/components/graph/GraphView"
import { Load, Page } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Dialog, Empty, Notice, Table, Tabs } from "@/components/ui"
import { useGet } from "@/lib/api"
import type { Source } from "@/lib/types"

interface Data {
  coverage: { total: number; with_method: number; with_population: number; with_variables: number; with_direction: number }
  matrix: { rows: string[]; cols: string[]; cells: { count: number; source_ids: number[] }[][] }
  methods: { method: string; count: number; source_ids: number[] }[]
  pairs: { iv: string; dv: string; positive: number[]; negative: number[]; null: number[]; mixed: number[]; conflict: boolean }[]
  gaps: { type: string; title: string; detail: string; source_ids: number[]; strength: "強" | "中" | "弱" }[]
  notice: string
}
interface Args { nodes: { id: string; type: "claim" | "source"; label: string }[]; edges: { from: string; to: string; relation: string }[] }
type Pick = (title: string, ids: number[]) => void

const METHODS: Record<string, string> = { quantitative: "量化", qualitative: "質性", mixed: "混合方法", review: "文獻回顧", theoretical: "理論", other: "其他" }
const DIRS = [["positive", "正向"], ["negative", "負向"], ["null", "不顯著"], ["mixed", "混合"]] as const
const RELATIONS: Record<string, string> = { support: "支持", oppose: "反對", null: "不顯著", mixed: "混合" }
const LAYERS: Layer[] = [{ type: "claim", label: "主張", round: 0 }, { type: "source", label: "文獻", round: 12 }]

function Radar({ d, pick }: { d: Data; pick: Pick }) {
  const c = d.coverage
  const max = Math.max(1, ...d.matrix.cells.flat().map((x) => x.count))
  const maxMethod = Math.max(1, ...d.methods.map((m) => m.count))
  return (
    <div className="space-y-4">
      <Notice>{d.notice}</Notice>
      <p className="text-[13px] text-muted">文獻 {c.total} 筆；已填方法 {c.with_method}、對象 {c.with_population}、變項 {c.with_variables}、結論方向 {c.with_direction}。</p>
      <Card>
        <CardTitle sub="格內是篇數，點格子看文獻">變項×研究對象</CardTitle>
        {!d.matrix.rows.length || !d.matrix.cols.length ? <p className="text-muted">需要在文獻庫填寫變項與研究對象。</p> : (
          <Table>
            <thead><tr><th>變項</th>{d.matrix.cols.map((x) => <th key={x}>{x}</th>)}</tr></thead>
            <tbody>{d.matrix.rows.map((v, i) => (
              <tr key={v}><th scope="row">{v}</th>{d.matrix.cells[i].map((cell, j) => {
                const pct = Math.round((cell.count / max) * 80)
                return (
                  <td key={j}>
                    <button type="button" disabled={!cell.count} aria-label={`${v}、${d.matrix.cols[j]}：${cell.count} 篇`}
                      onClick={() => pick(`${v}／${d.matrix.cols[j]}`, cell.source_ids)}
                      className={`h-9 w-full min-w-14 rounded border border-line tabular-nums ${pct > 45 ? "text-white" : cell.count ? "text-ink" : "text-muted"}`}
                      style={{ background: `color-mix(in srgb, var(--color-brand) ${pct}%, var(--color-surface))` }}>{cell.count}</button>
                  </td>
                )
              })}</tr>
            ))}</tbody>
          </Table>
        )}
      </Card>
      <Card>
        <CardTitle>研究方法分布</CardTitle>
        {d.methods.map((m) => (
          <button key={m.method} type="button" disabled={!m.count} onClick={() => pick(METHODS[m.method] ?? m.method, m.source_ids)}
            className="grid w-full grid-cols-[6rem_minmax(0,1fr)_2.5rem] items-center gap-2 py-1 text-left">
            <span>{METHODS[m.method] ?? m.method}</span>
            <span className="h-3 rounded bg-sunken"><span className="block h-3 rounded bg-brand" style={{ width: `${(m.count / maxMethod) * 100}%` }} /></span>
            <span className="text-right tabular-nums">{m.count}</span>
          </button>
        ))}
      </Card>
      <Card>
        <CardTitle sub="依庫內文獻標註的結論方向">變項關係與觀點衝突</CardTitle>
        {!d.pairs.length ? <p className="text-muted">需要文獻同時標記自變項與依變項。</p> : (
          <Table>
            <thead><tr><th>自變項 → 依變項</th>{DIRS.map(([k, l]) => <th key={k}>{l}</th>)}<th>判定</th></tr></thead>
            <tbody>{d.pairs.map((p) => (
              <tr key={`${p.iv}>${p.dv}`}>
                <td className="min-w-40">{p.iv} → {p.dv}</td>
                {DIRS.map(([k, l]) => <td key={k}>{p[k].length ? <Button size="sm" variant="outline" onClick={() => pick(`${p.iv} → ${p.dv}：${l}`, p[k])}>{p[k].length} 篇</Button> : <span className="text-muted">0</span>}</td>)}
                <td>{p.conflict ? <Badge tone="bad">衝突</Badge> : <span className="text-muted">無</span>}</td>
              </tr>
            ))}</tbody>
          </Table>
        )}
      </Card>
      <Card>
        <CardTitle>研究缺口（{d.gaps.length}）</CardTitle>
        {!d.gaps.length && <p className="text-muted">目前的欄位資料推不出缺口。</p>}
        {d.gaps.map((g, i) => (
          <div key={i} className="flex flex-wrap items-start gap-2 border-t border-line py-2">
            <Badge tone={g.strength === "強" ? "bad" : g.strength === "中" ? "warn" : "neutral"}>{g.strength}</Badge>
            <Badge>{g.type}</Badge>
            <div className="min-w-0 flex-1 basis-56"><p className="font-medium">{g.title}</p><p className="text-[13px] text-muted">{g.detail}</p></div>
            {g.source_ids.length > 0 && <Button size="sm" variant="ghost" onClick={() => pick(g.title, g.source_ids)}>相關文獻 {g.source_ids.length}</Button>}
          </div>
        ))}
      </Card>
    </div>
  )
}

function ArgumentMap({ a }: { a: Args }) {
  const [selected, setSelected] = useState<string | null>(null)
  const nodes = useMemo(() => a.nodes.map((n) => ({ id: n.id, type: n.type, label: n.label })), [a.nodes])
  const links = useMemo(() => a.edges.map((e) => ({ source: e.from, target: e.to, kind: e.relation })), [a.edges])
  const label = (id: string) => a.nodes.find((n) => n.id === id)?.label ?? id
  if (!a.nodes.length) return <Empty title="還沒有論點">文獻需標記自變項、依變項與結論方向。</Empty>
  return (
    <div className="space-y-3">
      <GraphView nodes={nodes} links={links} layers={LAYERS} selected={selected} onSelect={(id) => setSelected(id === selected ? null : id)} />
      <p className="text-[13px] text-muted">實線為支持，長虛線為反對，點線為不顯著，點劃線為混合。{selected && `目前選取：${label(selected)}`}</p>
      <Card>
        <CardTitle>清單檢視</CardTitle>
        <Table>
          <thead><tr><th>主張</th><th>文獻</th><th>關係</th></tr></thead>
          <tbody>{a.edges.map((e, i) => <tr key={i}><td className="min-w-44">{label(e.to)}</td><td>{label(e.from)}</td><td className="whitespace-nowrap">{RELATIONS[e.relation] ?? e.relation}</td></tr>)}</tbody>
        </Table>
      </Card>
    </div>
  )
}

export default function Gaps() {
  const gaps = useGet<Data>("/gaps")
  const args = useGet<Args>("/arguments")
  const sources = useGet<Source[]>("/sources")
  const [picked, setPicked] = useState<{ title: string; ids: number[] } | null>(null)
  return (
    <Page title="缺口雷達" sub="交叉比對庫內文獻的對象、方法、變項與結論方向。">
      <Tabs tabs={[
        {
          value: "radar", label: "缺口", content: <Load q={gaps}>{(d) => d.coverage.total
            ? <Radar d={d} pick={(title, ids) => setPicked({ title, ids })} />
            : <Empty title="文獻庫是空的">加入文獻並填寫變項、對象與結論方向後再回來。</Empty>}</Load>,
        },
        { value: "args", label: "論點圖譜", content: <Load q={args}>{(a) => <ArgumentMap a={a} />}</Load> },
      ]} />
      <Dialog open={!!picked} onOpenChange={(o) => !o && setPicked(null)} title={picked?.title ?? ""}>
        <Load q={sources}>{(list) => (
          <ul>{picked?.ids.map((id) => {
            const s = list.find((x) => x.id === id)
            return <li key={id} className="border-t border-line py-2 break-words first:border-0">{s ? <><p className="font-medium">{s.in_text} {s.title}</p><p className="text-[13px] text-muted">{s.findings}</p></> : `S${id}`}</li>
          })}</ul>
        )}</Load>
      </Dialog>
    </Page>
  )
}
