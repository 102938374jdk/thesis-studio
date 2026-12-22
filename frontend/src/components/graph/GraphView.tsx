import { drag, forceLink, forceManyBody, forceSimulation, forceX, select, zoom, zoomIdentity, type SimulationNodeDatum, type ZoomBehavior } from "d3"
import { Maximize, ZoomIn, ZoomOut } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui"
import { cn } from "@/lib/utils"

export interface GNode { id: string; type: string; label: string; flags?: string[] }
export interface GLink { source: string; target: string; kind: string; weight?: number }
export interface Layer { type: string; label: string; round: number }

const FLAGS: Record<string, string> = { orphan: "孤島", overused: "過度引用", uncited: "未引用", no_text: "尚無內文" }
export const flagLabel = (f: string) => FLAGS[f] ?? f
const DASH: Record<string, string | undefined> = { oppose: "9 5", null: "2 5", mixed: "9 4 2 4", studies: "2 4" }

const H = 46, GAP = 16, ROW = 66, BAND_GAP = 64, WIDTH = 1100
const textWidth = (s: string) => [...s].reduce((w, c) => w + (c.charCodeAt(0) > 255 ? 13 : 7.5), 0)
const clip = (s: string) => {
  let out = ""
  for (const c of s) {
    if (textWidth(out + c) > 180) return `${out}…`
    out += c
  }
  return out
}
type Placed = GNode & { x: number; y: number; w: number; text: string }

/** 先用力導向決定左右順序，再依層排成不重疊的列 */
function layout(nodes: GNode[], links: GLink[], layers: Layer[]) {
  const sim = nodes.map((n) => ({ id: n.id }) as SimulationNodeDatum & { id: string })
  const ids = new Set(sim.map((n) => n.id))
  forceSimulation(sim)
    .force("link", forceLink<(typeof sim)[number], { source: string; target: string }>(
      links.filter((l) => ids.has(l.source) && ids.has(l.target)).map((l) => ({ source: l.source, target: l.target }))).id((d) => d.id).distance(90))
    .force("charge", forceManyBody().strength(-180))
    .force("x", forceX(0).strength(0.05))
    .stop()
    .tick(200)
  const x = new Map(sim.map((n) => [n.id, n.x ?? 0]))
  const placed: Placed[] = []
  const bands: { label: string; y: number }[] = []
  let y = 0
  for (const layer of layers) {
    const list = nodes.filter((n) => n.type === layer.type).sort((a, b) => layer.type === "section" ? 0 : x.get(a.id)! - x.get(b.id)!) // 章節維持論文順序
    if (!list.length) continue
    bands.push({ label: layer.label, y })
    y += 30
    let row: Placed[] = [], used = 0
    const flush = () => {
      let left = (WIDTH - used + GAP) / 2
      for (const n of row) { n.x = left + n.w / 2; n.y = y + H / 2; left += n.w + GAP; placed.push(n) }
      if (row.length) y += ROW
      row = []; used = 0
    }
    for (const n of list) {
      const text = clip(n.label)
      const w = Math.max(76, textWidth(text), textWidth((n.flags ?? []).map(flagLabel).join("、"))) + 22
      if (used + w > WIDTH) flush()
      row.push({ ...n, x: 0, y: 0, w, text }); used += w + GAP
    }
    flush()
    y += BAND_GAP
  }
  return { placed, bands, height: Math.max(y - BAND_GAP, 100) }
}

export function GraphView({ nodes, links, layers, selected, highlight = [], focus, onSelect }:
  { nodes: GNode[]; links: GLink[]; layers: Layer[]; selected?: string | null; highlight?: string[]; focus?: { id: string; n: number } | null; onSelect: (id: string) => void }) {
  const svg = useRef<SVGSVGElement>(null)
  const world = useRef<SVGGElement>(null)
  const zoomer = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null)
  const base = useMemo(() => layout(nodes, links, layers), [nodes, links, layers])
  const [moved, setMoved] = useState<Record<string, { x: number; y: number }>>({})
  const at = new Map(base.placed.map((n) => [n.id, { ...n, ...moved[n.id] }]))

  const fit = () => {
    const el = svg.current
    if (!el || !zoomer.current) return
    const { clientWidth: w, clientHeight: h } = el
    // 下限 0.55 讓小螢幕字仍可讀，超出部分用拖移看
    const k = Math.max(0.55, Math.min(1, w / (WIDTH + 40), h / (base.height + 40)))
    select(el).call(zoomer.current.transform, zoomIdentity.translate((w - WIDTH * k) / 2, 16).scale(k))
  }
  useEffect(() => {
    const el = svg.current!
    const z = zoom<SVGSVGElement, unknown>().scaleExtent([0.2, 3]).on("zoom", (e) => world.current?.setAttribute("transform", String(e.transform)))
    zoomer.current = z
    select(el).call(z)
    return () => { select(el).on(".zoom", null) }
  }, [])
  useEffect(() => { setMoved({}); fit() }, [base])
  useEffect(() => {
    const n = focus && base.placed.find((p) => p.id === focus.id)
    if (n && svg.current && zoomer.current) select(svg.current).call(zoomer.current.translateTo, n.x, n.y)
  }, [focus])

  // 節點拖曳（d3-drag 會阻止事件冒泡，不會同時平移畫布）
  const positions = useRef(at)
  positions.current = at
  useEffect(() => {
    const d = drag<SVGGElement, unknown>()
      .container(() => world.current!)
      .clickDistance(4)
      .subject(function () { return positions.current.get(this.dataset.id!)! })
      .on("drag", function (e) { const id = this.dataset.id!; setMoved((m) => ({ ...m, [id]: { x: e.x, y: e.y } })) })
    const sel = select(world.current!).selectAll<SVGGElement, unknown>("g[data-id]")
    sel.call(d)
    return () => { sel.on(".drag", null) }
  }, [base])

  const near = new Set(selected ? [selected, ...links.flatMap((l) => (l.source === selected ? [l.target] : l.target === selected ? [l.source] : []))] : highlight)
  const scale = (k: number) => svg.current && zoomer.current && select(svg.current).call(zoomer.current.scaleBy, k)

  return (
    <div className="relative overflow-hidden rounded-lg border border-line bg-surface">
      <div className="flex justify-end gap-1 border-b border-line p-1">
        <Button size="icon" variant="ghost" aria-label="放大" onClick={() => scale(1.3)}><ZoomIn /></Button>
        <Button size="icon" variant="ghost" aria-label="縮小" onClick={() => scale(1 / 1.3)}><ZoomOut /></Button>
        <Button size="icon" variant="ghost" aria-label="回到全圖" onClick={() => { setMoved({}); fit() }}><Maximize /></Button>
      </div>
      <svg ref={svg} role="group" aria-label="關係圖。鍵盤與螢幕閱讀器可改用清單檢視" className="block h-[60dvh] min-h-80 w-full touch-none">
        <g ref={world}>
          {base.bands.map((b) => (
            <g key={b.label}>
              <line x1={0} x2={WIDTH} y1={b.y} y2={b.y} className="stroke-line" />
              <text x={0} y={b.y + 18} className="fill-muted text-[13px]">{b.label}</text>
            </g>
          ))}
          {links.map((l, i) => {
            const a = at.get(l.source), b = at.get(l.target)
            if (!a || !b) return null
            const on = near.has(l.source) && near.has(l.target)
            return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} strokeDasharray={DASH[l.kind]} strokeWidth={Math.min(1 + (l.weight ?? 1) * 0.5, 4)}
              className={l.kind === "oppose" ? "stroke-mark" : l.kind === "support" ? "stroke-ok" : "stroke-muted"} opacity={near.size ? (on ? 1 : 0.1) : 0.4} />
          })}
          {base.placed.map((p) => {
            const n = at.get(p.id)!
            const flags = n.flags ?? []
            const alert = flags.some((f) => f === "orphan" || f === "overused")
            const round = layers.find((l) => l.type === n.type)?.round ?? 4
            return (
              <g key={n.id} data-id={n.id} transform={`translate(${n.x},${n.y})`} className="cursor-pointer" opacity={near.size && !near.has(n.id) ? 0.4 : 1} onClick={() => onSelect(n.id)}>
                <title>{[n.label, ...flags.map(flagLabel)].join("，")}</title>
                <rect x={-n.w / 2} y={-H / 2} width={n.w} height={H} rx={round}
                  strokeWidth={n.id === selected ? 3 : alert ? 2.5 : 1} strokeDasharray={alert ? "6 3" : undefined}
                  className={cn(flags.includes("overused") ? "fill-warn-soft" : flags.includes("orphan") ? "fill-mark-soft" : "fill-surface",
                    n.id === selected ? "stroke-brand" : alert ? "stroke-mark" : "stroke-muted")} />
                <text textAnchor="middle" y={flags.length ? -3 : 5} className="fill-ink text-[13px] select-none">{n.text}</text>
                {flags.length > 0 && <text textAnchor="middle" y={15} className={cn("text-[11px] select-none", alert ? "fill-mark font-bold" : "fill-muted")}>{alert ? "！" : ""}{flags.map(flagLabel).join("、")}</text>}
              </g>
            )
          })}
        </g>
      </svg>
    </div>
  )
}
