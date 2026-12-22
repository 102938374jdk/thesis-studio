/* 分析結果圖表：依契約 figures 的 8 種 type 繪製。標題一律放在圖外，避免與圖形重疊。 */
import { Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts"

/** Okabe–Ito 色盲友善六色 */
const COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
const DASH = ["", "6 3", "2 3", "8 3 2 3", "4 4", "1 3"]

const num = (v: unknown) => (typeof v === "number" ? Number(v.toFixed(3)).toString() : String(v ?? ""))
const short = (v: unknown, n = 10) => { const s = num(v); return s.length > n ? s.slice(0, n) + "…" : s }
const axis = { fontSize: 12, fill: "var(--color-muted)" }

export function Figure({ figure: f }: { figure: Record<string, any> }) {
  return (
    <figure className={`min-w-0 rounded-md border border-line p-3 ${f.type === "forest" ? "col-span-full" : ""}`}>
      {f.title && <figcaption className="mb-2 text-[13px] font-medium">{f.title}</figcaption>}
      <Body f={f} />
    </figure>
  )
}

function Body({ f }: { f: Record<string, any> }) {
  if (f.type === "heatmap") return <Heatmap labels={f.labels} matrix={f.matrix} />
  if (f.type === "path") return <PathDiagram nodes={f.nodes} edges={f.edges} between={f.betweenLabel} />
  if (f.type === "dendrogram") return <Dendrogram f={f} />
  if (f.type === "scatter") return <ScatterFig f={f} />
  if (f.type === "forest") return <Forest f={f} />
  const data: any[] = f.data ?? []
  const hist = f.type === "histogram"
  const x: string = hist ? "bin" : f.x
  const series: string[] = hist ? ["count"] : f.series
  const grid = <CartesianGrid stroke="var(--color-line)" vertical={false} />
  const common = [
    <XAxis key="x" dataKey={(d) => d[x]} tick={axis} tickFormatter={(v) => short(v)} minTickGap={8}
      {...(f.numeric ? { type: "number" as const, domain: ["dataMin", "dataMax"] } : {})} />,
    <YAxis key="y" tick={axis} width={44} tickFormatter={num} />,
    <Tooltip key="t" formatter={(v) => num(v)} />,
    series.length > 1 ? <Legend key="l" wrapperStyle={{ fontSize: 12 }} /> : null,
  ]
  return (
    <ResponsiveContainer width="100%" height={260}>
      {f.type === "line" ? (
        <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
          {grid}{common}
          {series.map((s, i) => <Line key={s} dataKey={(d) => d[s]} name={s} stroke={COLORS[i % 6]} strokeDasharray={DASH[i % 6]} strokeWidth={2} dot={(f.dots === true || data.length <= 12) && { strokeDasharray: "0" }} isAnimationActive={false} />)}
        </LineChart>
      ) : (
        <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 4 }} barCategoryGap={hist ? 1 : "20%"}>
          {grid}{common}
          {series.map((s, i) => <Bar key={s} dataKey={(d) => d[s]} name={s} fill={COLORS[i % 6]} isAnimationActive={false} />)}
        </BarChart>
      )}
    </ResponsiveContainer>
  )
}

function ScatterFig({ f }: { f: Record<string, any> }) {
  const line: any[] = f.line ?? []
  return (
    <>
      {f.yLabel && <p className="text-xs text-muted">縱軸：{f.yLabel}</p>}
      <ResponsiveContainer width="100%" height={260}>
        <ComposedChart margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid stroke="var(--color-line)" />
          <XAxis type="number" dataKey="x" name={f.xLabel || "x"} domain={["auto", "auto"]} tick={axis} tickFormatter={num} />
          <YAxis type="number" dataKey="y" name={f.yLabel || "y"} domain={["auto", "auto"]} tick={axis} width={44} tickFormatter={num} />
          <Tooltip formatter={(v) => num(v)} />
          <Scatter data={f.data} fill={COLORS[0]} fillOpacity={0.6} isAnimationActive={false} />
          {line.length > 0 && <Line data={line} dataKey="y" stroke={COLORS[1]} strokeWidth={2} dot={false} activeDot={false} isAnimationActive={false} />}
        </ComposedChart>
      </ResponsiveContainer>
      {f.xLabel && <p className="text-center text-xs text-muted">橫軸：{f.xLabel}</p>}
    </>
  )
}

interface ForestRow { label: string; est: number; low: number; high: number; weight?: number; pred_low?: number | null; pred_high?: number | null }

/** 12px 字的概略寬度：中日韓全形約 12px，其他約 7.5px */
const textWidth = (s: string) => [...s].reduce((w, c) => w + (c.charCodeAt(0) > 0x2e7f ? 12 : 7.5), 0)
const fit = (s: string, max: number) => {
  if (textWidth(s) <= max) return s
  const chars = [...s]
  while (chars.length && textWidth(chars.join("") + "…") > max) chars.pop()
  return chars.join("") + "…"
}

/** 森林圖：左欄名稱、中間方塊＋CI 線、右欄數值；固定像素寬度，窄螢幕橫向捲動 */
function Forest({ f }: { f: Record<string, any> }) {
  const rows: ForestRow[] = f.rows ?? [], sum: ForestRow | undefined = f.summary
  const refs: number[] = f.refs ?? []
  const log = f.log === true, nil: number = f.null
  const t = (v: number) => (log ? Math.log(v) : v)
  const fmt = (v: number) => (Math.abs(v) >= 1000 || (v !== 0 && Math.abs(v) < 0.005) ? v.toPrecision(2) : v.toFixed(2))
  const value = (r: ForestRow) => `${fmt(r.est)} [${fmt(r.low)}, ${fmt(r.high)}]`
  const hasPred = sum?.pred_low != null && sum?.pred_high != null
  const predText = hasPred ? `[${fmt(sum!.pred_low!)}, ${fmt(sum!.pred_high!)}]` : ""
  const all = [...rows, ...(sum ? [sum] : [])]
  const ends = [nil, ...refs, ...all.flatMap((r) => [r.low, r.high]), ...(hasPred ? [sum!.pred_low!, sum!.pred_high!] : [])]
    .map(t).filter((v) => Number.isFinite(v))
  const min = Math.min(...ends), max = Math.max(...ends), pad = (max - min) * 0.05 || 1
  const lo = min - pad, hi = max + pad
  const labelW = Math.min(window.innerWidth < 640 ? 96 : 240, Math.ceil(Math.max(60, ...all.map((r) => textWidth(r.label))))) + 4, plotW = window.innerWidth < 640 ? 170 : 260, gap = 16, rowH = 24, top = 26
  const valueW = Math.ceil(Math.max(...all.map((r) => textWidth(value(r))), textWidth(predText), textWidth("估計值 [CI]"))) + 8
  const x0 = labelW + gap, x1 = x0 + plotW, W = x1 + gap + valueW
  const x = (v: number) => x0 + ((t(v) - lo) / (hi - lo)) * plotW
  const count = rows.length + (sum ? 1 : 0) + (hasPred ? 1 : 0)
  const axisY = top + count * rowH + 4, H = axisY + 40
  const y = (i: number) => top + i * rowH + rowH / 2
  const maxWeight = Math.max(...rows.map((r) => r.weight ?? 0), 0)

  // 刻度：候選值依「無效值優先」挑選，彼此太近就略過，避免文字重疊
  const real = (v: number) => (log ? Math.exp(v) : v)
  const step = (() => { const raw = (hi - lo) / 4, p = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? p * 10 })()
  const candidates = log
    ? [0.001, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 1000, real(lo + pad), real(hi - pad)]
    : Array.from({ length: Math.floor((hi - Math.ceil(lo / step) * step) / step) + 1 }, (_, i) => Math.ceil(lo / step) * step + i * step)
  const tickText = (v: number) => Number(v.toPrecision(3)).toString()
  const ticks: number[] = []
  for (const v of [nil, ...candidates]) {
    if (!(t(v) >= lo && t(v) <= hi)) continue
    if (ticks.every((u) => Math.abs(x(u) - x(v)) >= (textWidth(tickText(u)) + textWidth(tickText(v))) / 2 + 8)) ticks.push(v)
  }

  const head = (text: string, at: number, anchor: "start" | "end") => <text x={at} y={14} textAnchor={anchor} fontSize={12} fontWeight={600} fill="var(--color-ink)">{text}</text>
  const label = (text: string, i: number, bold = false) => (
    <text x={0} y={y(i) + 4} fontSize={12} fontWeight={bold ? 600 : 400} fill="var(--color-ink)"><title>{text}</title>{fit(text, labelW)}</text>
  )
  const number = (text: string, i: number) => <text x={W - 2} y={y(i) + 4} textAnchor="end" fontSize={12} fill="var(--color-ink)">{text}</text>

  return (
    <>
      <div className="max-h-[36rem] overflow-auto">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="mx-auto block" role="img"
          aria-label={all.map((r) => `${r.label}：${value(r)}`).join("；")}>
          {head(sum ? "研究" : "項目", 0, "start")}
          {head("估計值 [CI]", W - 2, "end")}
          <line x1={x(nil)} x2={x(nil)} y1={top} y2={axisY} stroke="var(--color-muted)" strokeDasharray="4 3" />
          {refs.map((v, i) => <line key={i} x1={x(v)} x2={x(v)} y1={top} y2={axisY} stroke="var(--color-mark)" strokeDasharray="2 3" />)}
          {rows.map((r, i) => {
            const side = r.weight != null && maxWeight > 0 ? 4 + 10 * Math.sqrt(r.weight / maxWeight) : 9
            return (
              <g key={i}>
                {label(r.label, i)}
                <line x1={x(r.low)} x2={x(r.high)} y1={y(i)} y2={y(i)} stroke={COLORS[0]} strokeWidth={1.5} />
                <rect x={x(r.est) - side / 2} y={y(i) - side / 2} width={side} height={side} fill={COLORS[0]} />
                {number(value(r), i)}
              </g>
            )
          })}
          {sum && (
            <g>
              {label(sum.label, rows.length, true)}
              <polygon points={`${x(sum.low)},${y(rows.length)} ${x(sum.est)},${y(rows.length) - 7} ${x(sum.high)},${y(rows.length)} ${x(sum.est)},${y(rows.length) + 7}`} fill={COLORS[1]} />
              {number(value(sum), rows.length)}
            </g>
          )}
          {hasPred && (
            <g>
              {label("預測區間", rows.length + 1)}
              <line x1={x(sum!.pred_low!)} x2={x(sum!.pred_high!)} y1={y(rows.length + 1)} y2={y(rows.length + 1)} stroke={COLORS[1]} strokeWidth={3} />
              {number(predText, rows.length + 1)}
            </g>
          )}
          <line x1={x0} x2={x1} y1={axisY} y2={axisY} stroke="var(--color-muted)" />
          {ticks.map((v) => (
            <g key={v}>
              <line x1={x(v)} x2={x(v)} y1={axisY} y2={axisY + 4} stroke="var(--color-muted)" />
              <text x={x(v)} y={axisY + 17} textAnchor="middle" fontSize={12} fill="var(--color-muted)">{tickText(v)}</text>
            </g>
          ))}
          {f.xLabel && <text x={(x0 + x1) / 2} y={axisY + 34} textAnchor="middle" fontSize={12} fill="var(--color-muted)"><title>{f.xLabel}</title>{fit(f.xLabel, plotW)}</text>}
        </svg>
      </div>
      <p className="mt-1 text-xs text-muted">{sum ? "方塊是各研究（越大權重越高），橫線是信賴區間，菱形是合併結果；直虛線代表沒有效果。" : "方塊是估計值，橫線是信賴區間；灰色虛線是 0，有色虛線是可接受界限。"}窄螢幕可左右捲動。</p>
    </>
  )
}

function Heatmap({ labels, matrix }: { labels: string[]; matrix: (number | null)[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-xs">
        <thead>
          <tr><td />{labels.map((l) => <th key={l} title={l} className="px-1 py-1 font-medium whitespace-nowrap">{short(l, 8)}</th>)}</tr>
        </thead>
        <tbody>
          {labels.map((l, i) => (
            <tr key={l}>
              <th title={l} className="pr-2 text-right font-medium whitespace-nowrap">{short(l, 12)}</th>
              {labels.map((c, j) => {
                const v = matrix[i]?.[j]
                return (
                  <td key={c} title={`${l} × ${c}：${v == null ? "無法計算" : v.toFixed(3)}`} className="h-9 min-w-12 rounded-sm text-center tabular-nums"
                    style={v == null ? undefined : { background: `color-mix(in srgb, ${COLORS[v >= 0 ? 0 : 1]} ${Math.round(Math.min(Math.abs(v), 1) * 45)}%, transparent)` }}>
                    {v == null ? "—" : v.toFixed(2).replace(/^(-?)0\./, "$1.")}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs text-muted">藍色為正相關，橘色為負相關，顏色越深關聯越強。</p>
    </div>
  )
}

interface Node { id: string; label: string }
interface Edge { from: string; to: string; label?: string }

/** 橫向樹狀圖：左邊是名稱，越往右合併代表越不像；虛線是切開的位置 */
function Dendrogram({ f }: { f: Record<string, any> }) {
  const leaves = f.leaves as string[], row = 20, x0 = 130, W = 560, H = leaves.length * row + 10
  const x = (v: number) => x0 + (v / f.max) * (W - x0 - 15), y = (v: number) => 5 + row / 2 + v * row
  return (
    <div className="max-h-[36rem] overflow-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="mx-auto w-full max-w-2xl min-w-[17rem]" role="img" aria-label={`樹狀圖，由上到下：${leaves.join("、")}`}>
        {leaves.map((l, i) => <text key={i} x={x0 - 8} y={y(i) + 4} textAnchor="end" fontSize={12} fill="var(--color-ink)"><title>{l}</title>{short(l, 9)}</text>)}
        {(f.links as [number, number][][]).map((p, i) => <polyline key={i} points={p.map(([a, b]) => `${x(a)},${y(b)}`).join(" ")} fill="none" stroke={COLORS[0]} strokeWidth={1.5} />)}
        <line x1={x(f.cut)} x2={x(f.cut)} y1={0} y2={H} stroke="var(--color-mark)" strokeDasharray="4 3" />
      </svg>
      <p className="mt-1 text-[13px] text-muted">越早（越靠左）連在一起，代表越像。虛線切到幾條橫線，就是分成幾群。</p>
    </div>
  )
}

/** 中介模型畫三角形；CFA 畫構面（左）到題項（右），構面間相關另列文字 */
function PathDiagram({ nodes, edges, between: betweenLabel }: { nodes: Node[]; edges: Edge[]; between?: string }) {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const triangle = nodes.length === 3 && ["X", "M", "Y"].every((id) => byId.has(id))
  const targets = new Set(edges.map((e) => e.to))
  const sources = new Set(edges.map((e) => e.from))
  const factors = nodes.filter((n) => sources.has(n.id) && edges.some((e) => e.from === n.id && !sources.has(e.to)))
  const factorIds = new Set(factors.map((n) => n.id))
  const items = nodes.filter((n) => targets.has(n.id) && !factorIds.has(n.id))
  const loadings = edges.filter((e) => factorIds.has(e.from) && !factorIds.has(e.to))
  const between = triangle ? [] : edges.filter((e) => factorIds.has(e.from) && factorIds.has(e.to))

  const W = 560
  const pos = new Map<string, { x: number; y: number }>()
  let H = 220
  if (triangle) {
    pos.set("X", { x: 90, y: 175 }); pos.set("M", { x: 280, y: 40 }); pos.set("Y", { x: 470, y: 175 })
  } else {
    H = Math.max(items.length * 40, factors.length * 56) + 10
    items.forEach((n, i) => pos.set(n.id, { x: 470, y: 25 + i * 40 }))
    factors.forEach((n, i) => {
      const ys = loadings.filter((e) => e.from === n.id).map((e) => pos.get(e.to)!.y)
      pos.set(n.id, { x: 90, y: ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 25 + i * 56 })
    })
  }
  const drawn = triangle ? edges : loadings
  return (
    <>
      <div className="overflow-x-auto">
        <svg viewBox={`0 0 ${W} ${H}`} className="mx-auto w-full max-w-2xl min-w-[17rem]" role="img" aria-label={drawn.map((e) => `${byId.get(e.from)?.label} 到 ${byId.get(e.to)?.label} ${e.label ?? ""}`).join("；")}>
          <defs><marker id="path-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--color-muted)" /></marker></defs>
          {drawn.map((e, i) => {
            const a = pos.get(e.from), b = pos.get(e.to)
            if (!a || !b) return null
            // 端點裁到節點框外
            const dx = b.x - a.x, dy = b.y - a.y
            const t = Math.min(76 / Math.abs(dx || 1e-6), 17 / Math.abs(dy || 1e-6))
            const x1 = a.x + dx * t, y1 = a.y + dy * t, x2 = b.x - dx * t, y2 = b.y - dy * t
            const at = triangle ? 0.5 : 0.72
            const lx = x1 + (x2 - x1) * at, ly = y1 + (y2 - y1) * at
            return (
              <g key={i}>
                <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="var(--color-muted)" markerEnd="url(#path-arrow)" />
                {e.label && <><rect x={lx - 24} y={ly - 9} width={48} height={18} rx={3} fill="var(--color-surface)" /><text x={lx} y={ly + 4} textAnchor="middle" fontSize={12} fill="var(--color-ink)">{e.label}</text></>}
              </g>
            )
          })}
          {nodes.map((n) => {
            const p = pos.get(n.id)
            return p && (
              <g key={n.id}>
                <title>{n.label}</title>
                <rect x={p.x - 75} y={p.y - 16} width={150} height={32} rx={factorIds.has(n.id) || triangle ? 16 : 4} fill="var(--color-brand-soft)" stroke="var(--color-brand)" />
                <text x={p.x} y={p.y + 4} textAnchor="middle" fontSize={12} fill="var(--color-ink)">{short(n.label, 11)}</text>
              </g>
            )
          })}
        </svg>
      </div>
      {between.length > 0 && <p className="mt-2 text-[13px] text-muted">{betweenLabel ?? "構面相關"}：{between.map((e) => `${byId.get(e.from)?.label} ${betweenLabel ? "→" : "與"} ${byId.get(e.to)?.label} ${e.label ?? ""}`).join("；")}</p>}
    </>
  )
}
