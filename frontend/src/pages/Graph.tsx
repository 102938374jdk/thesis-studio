import { useMemo, useState } from "react"
import { flagLabel, GraphView, type Layer } from "@/components/graph/GraphView"
import { Load, Page } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Empty, Input, Table, Tabs } from "@/components/ui"
import { useGet } from "@/lib/api"

interface Node { id: string; type: string; label: string; detail: string; cite_count: number; flags: string[] }
interface Data {
  nodes: Node[]; links: { source: string; target: string; type: string; weight: number }[]
  issues: { type: string; label: string; detail: string; node_ids: string[] }[]
}
const LAYERS: Layer[] = [{ type: "section", label: "章節層", round: 0 }, { type: "source", label: "文獻層", round: 12 }, { type: "variable", label: "變項層", round: 23 }]
const TYPES: Record<string, string> = { section: "章節", source: "文獻", variable: "變項" }

function View({ data }: { data: Data }) {
  const [shown, setShown] = useState<Record<string, boolean>>({ section: true, source: true, variable: true })
  const [selected, setSelected] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<string[]>([])
  const [focus, setFocus] = useState<{ id: string; n: number } | null>(null)
  const [search, setSearch] = useState("")
  const [miss, setMiss] = useState(false)
  const nodes = useMemo(() => data.nodes.filter((n) => shown[n.type]), [data.nodes, shown])
  const links = useMemo(() => {
    const ids = new Set(nodes.map((n) => n.id))
    return data.links.filter((l) => ids.has(l.source) && ids.has(l.target)).map((l) => ({ ...l, kind: l.type }))
  }, [data.links, nodes])
  const byId = new Map(data.nodes.map((n) => [n.id, n]))
  const neighbours = (id: string) => data.links.flatMap((l) => (l.source === id ? [byId.get(l.target)] : l.target === id ? [byId.get(l.source)] : [])).filter((n) => !!n)
  const node = selected ? byId.get(selected) : undefined
  const go = (id: string) => setFocus((f) => ({ id, n: (f?.n ?? 0) + 1 }))
  const pick = (id: string) => { setSelected(id); setHighlight([]); go(id) }
  const locate = () => {
    const k = search.trim().toLowerCase()
    const hit = k && data.nodes.find((n) => `${n.label} ${n.detail}`.toLowerCase().includes(k))
    setMiss(!hit)
    if (hit) { setShown((s) => ({ ...s, [hit.type]: true })); pick(hit.id) }
  }
  const showIssue = (ids: string[]) => {
    setShown({ section: true, source: true, variable: true })
    setSelected(null)
    setHighlight(ids)
    if (ids[0]) go(ids[0])
  }

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          {LAYERS.map((l) => <Checkbox key={l.type} checked={shown[l.type]} label={TYPES[l.type]} onCheckedChange={(c) => setShown({ ...shown, [l.type]: c })} />)}
          <form className="flex min-w-0 gap-2" onSubmit={(e) => { e.preventDefault(); locate() }}>
            <Input aria-label="搜尋節點" placeholder="搜尋節點" className="w-44 min-w-0" value={search} onChange={(e) => { setSearch(e.target.value); setMiss(false) }} />
            <Button type="submit" variant="outline">定位</Button>
          </form>
          {miss && <span role="status" className="text-mark">找不到符合的節點</span>}
        </div>
        <Tabs tabs={[
          {
            value: "graph", label: "圖形", content: <>
              <GraphView nodes={nodes} links={links} layers={LAYERS} selected={selected} highlight={highlight} focus={focus} onSelect={(id) => { setSelected(id === selected ? null : id); setHighlight([]) }} />
              <p className="mt-2 text-[13px] text-muted">方角是章節、圓角是文獻、膠囊形是變項。實線為引用，點線為研究變項；虛線粗框表示孤島或過度引用。</p>
            </>,
          },
          {
            value: "list", label: "清單", content: (
              <Table>
                <thead><tr><th>類型</th><th>名稱</th><th>引用次數</th><th>狀態</th><th>連結到</th></tr></thead>
                <tbody>{nodes.map((n) => (
                  <tr key={n.id}>
                    <td className="whitespace-nowrap">{TYPES[n.type] ?? n.type}</td>
                    <td className="min-w-40"><button type="button" className="text-left underline underline-offset-4" onClick={() => setSelected(n.id)}>{n.label}</button></td>
                    <td className="tabular-nums">{n.cite_count}</td>
                    <td className="whitespace-nowrap">{n.flags.map(flagLabel).join("、") || "—"}</td>
                    <td className="min-w-52">{neighbours(n.id).map((x) => x.label).join("、") || "—"}</td>
                  </tr>
                ))}</tbody>
              </Table>
            ),
          },
        ]} />
      </div>
      <div className="space-y-4">
        <Card aria-live="polite">
          <CardTitle>節點詳情</CardTitle>
          {!node ? <p className="text-muted">點選節點查看。</p> : <div className="space-y-2 break-words">
            <p className="font-medium">{node.label}</p>
            <p className="text-muted">{node.detail}</p>
            <div className="flex flex-wrap gap-1"><Badge>{TYPES[node.type]}</Badge><Badge>引用 {node.cite_count}</Badge>{node.flags.map((f) => <Badge key={f} tone={f === "orphan" || f === "overused" ? "bad" : "neutral"}>{flagLabel(f)}</Badge>)}</div>
            <ul>{neighbours(node.id).map((x) => <li key={x.id}><button type="button" className="py-0.5 text-left underline underline-offset-4" onClick={() => pick(x.id)}>{x.label}</button></li>)}</ul>
          </div>}
        </Card>
        <Card>
          <CardTitle>待處理（{data.issues.length}）</CardTitle>
          {!data.issues.length && <p className="text-muted">沒有發現問題。</p>}
          <ul className="max-h-96 overflow-y-auto">{data.issues.map((i, k) => (
            <li key={k} className="border-t border-line first:border-0">
              <button type="button" className="w-full py-2 text-left break-words hover:bg-sunken" onClick={() => showIssue(i.node_ids)}>
                <span className="block font-medium">{i.label}</span><span className="text-[13px] text-muted">{i.detail}</span>
              </button>
            </li>
          ))}</ul>
        </Card>
      </div>
    </div>
  )
}

export default function Graph() {
  const q = useGet<Data>("/graph")
  return (
    <Page title="知識圖譜" sub="章節、文獻與變項的引用關係。">
      <Load q={q}>{(d) => d.nodes.length ? <View data={d} /> : <Empty title="沒有可畫的資料">先在文獻庫加入文獻，或撰寫章節。</Empty>}</Load>
    </Page>
  )
}
