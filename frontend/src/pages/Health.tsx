import { Link } from "react-router-dom"
import { Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Empty, Table } from "@/components/ui"
import { useGet, useProject } from "@/lib/api"
import { nf } from "@/lib/utils"

interface Place { section_id: number; block_id: number | null; excerpt: string }
interface Report {
  score: number
  score_parts: { name: string; score: number; max: number; detail: string }[]
  chapters: { id: number; number: number; title: string; chars: number; target: number; ratio: number; paragraphs: number; cited_paragraphs: number; citation_coverage: number; citations: number }[]
  ai_tone: { total: number; per_thousand: number; hits: { phrase: string; category: string; count: number; suggestion: string; places: Place[] }[] }
  long_sentences: { section_id: number; block_id: number | null; length: number; excerpt: string }[]
  totals: { chars: number; citations: number; sources_used: number; sources_total: number }
}

const pct = (v: number) => `${Math.round(v * 100)}%`

function Bar({ value, label }: { value: number; label: string }) {
  return (
    <div role="meter" aria-label={label} aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-brand-soft">
      <div className="h-full rounded-full bg-brand" style={{ width: pct(Math.min(1, Math.max(0, value))) }} />
    </div>
  )
}

export default function Health() {
  const q = useGet<Report>("/health")
  return (
    <Page title="進度與健康度" sub="依目前稿件與文獻庫即時計算。分數只反映可機器檢查的項目，不代表論文品質。">
      <Load q={q}>{(r) => <Body r={r} />}</Load>
    </Page>
  )
}

function Body({ r }: { r: Report }) {
  const { slug } = useProject()
  const to = (p: string) => `/p/${slug}/${p}`
  const at = (p: { section_id: number; block_id: number | null }) => to(`writing?section=${p.section_id}${p.block_id ? `&block=${p.block_id}` : ""}`)
  const t = r.totals
  const next: [boolean, string, string][] = [
    [!t.sources_total, "library", "加入文獻"],
    [!t.chars, "writing", "開始寫作"],
    [!t.chars, "quant", "上傳資料做分析"],
  ]
  const todo = next.filter((x) => x[0])

  return (
    <div className="space-y-4">
      {todo.length > 0 && (
        <Empty title={t.chars ? "文獻庫還是空的" : "這個專案還沒有正文"}
          action={<div className="flex flex-wrap justify-center gap-2">{todo.map(([, p, label], i) => <Button key={p} asChild variant={i ? "outline" : "default"}><Link to={to(p)}>{label}</Link></Button>)}</div>}>
          {t.chars ? "加入文獻後，才能計算引用覆蓋率與文獻使用廣度。" : "寫入內容後，這裡會顯示分數、字數進度與用語檢查。"}
        </Empty>
      )}

      <div className="grid gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <Card className="flex flex-col justify-center text-center">
          <p className="text-[13px] text-muted">總分</p>
          <p className="text-5xl font-semibold tabular-nums">{r.score}<span className="text-lg font-normal text-muted"> / 100</span></p>
          <dl className="mt-3 grid grid-cols-3 gap-1 text-xs text-muted">
            <div><dt>字數</dt><dd className="text-sm text-ink tabular-nums">{nf(t.chars)}</dd></div>
            <div><dt>引用次數</dt><dd className="text-sm text-ink tabular-nums">{t.citations}</dd></div>
            <div><dt>已用文獻</dt><dd className="text-sm text-ink tabular-nums">{t.sources_used}/{t.sources_total}</dd></div>
          </dl>
        </Card>
        <Card>
          <CardTitle sub="各項滿分相加為 100，未拿到的分數即為扣分。">分數組成</CardTitle>
          <ul className="space-y-2.5">
            {r.score_parts.map((p) => {
              const lost = Math.round((p.max - p.score) * 10) / 10
              return (
                <li key={p.name}>
                  <div className="flex flex-wrap justify-between gap-x-3">
                    <span className="font-medium">{p.name}</span>
                    <span className="tabular-nums">{p.score} / {p.max}{lost > 0 && <span className="ml-2 text-mark">扣 {lost}</span>}</span>
                  </div>
                  <Bar value={p.max ? p.score / p.max : 0} label={p.name} />
                  <p className="mt-0.5 text-xs text-muted">{p.detail}</p>
                </li>
              )
            })}
          </ul>
        </Card>
      </div>

      <Card>
        <CardTitle sub="引用覆蓋率＝有附引用的段落比例。第四章為研究結果，不列入覆蓋率評分。">各章進度</CardTitle>
        <Table>
          <thead><tr><th>章</th><th className="w-1/3">字數 / 目標</th><th className="w-1/3">引用覆蓋率</th><th>引用次數</th></tr></thead>
          <tbody>{r.chapters.map((c) => (
            <tr key={c.id}>
              <td className="min-w-28">第 {c.number} 章<span className="block text-xs text-muted">{c.title}</span></td>
              <td className="min-w-36"><p className="whitespace-nowrap tabular-nums">{nf(c.chars)} / {nf(c.target)}（{pct(c.ratio)}）</p><Bar value={c.ratio} label={`第 ${c.number} 章字數`} /></td>
              <td className="min-w-36">
                {c.paragraphs ? <><p className="whitespace-nowrap tabular-nums">{c.cited_paragraphs} / {c.paragraphs} 段（{pct(c.citation_coverage)}）</p><Bar value={c.citation_coverage} label={`第 ${c.number} 章引用覆蓋率`} /></> : <span className="text-muted">尚無段落</span>}
              </td>
              <td className="tabular-nums">{c.citations}</td>
            </tr>
          ))}</tbody>
        </Table>
      </Card>

      <Card>
        <CardTitle sub={`超出容許次數的套語、誇飾與非臺灣用語，共 ${r.ai_tone.total} 處（每千字 ${r.ai_tone.per_thousand} 處）。`}>AI 腔詞彙</CardTitle>
        {!r.ai_tone.hits.length ? <p className="text-muted">{t.chars ? "沒有命中任何詞彙。" : "尚無正文可檢查。"}</p> : (
          <ul className="divide-y divide-line">
            {r.ai_tone.hits.map((h) => (
              <li key={h.phrase} className="py-2.5">
                <p className="flex flex-wrap items-center gap-2"><strong>{h.phrase}</strong><Badge>{h.category}</Badge><Badge tone="bad">{h.count} 次</Badge></p>
                <p className="text-[13px]">{h.suggestion}</p>
                <details>
                  <summary className="text-[13px] text-brand">查看位置{h.count > h.places.length && `（前 ${h.places.length} 處）`}</summary>
                  <ul className="mt-1 space-y-1">{h.places.map((p, i) => <li key={i}><Link className="text-[13px] break-all text-brand underline underline-offset-2" to={at(p)}>…{p.excerpt}…</Link></li>)}</ul>
                </details>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardTitle sub="超過 80 字的句子，建議拆句。最多列 30 句。">過長句</CardTitle>
        {!r.long_sentences.length ? <p className="text-muted">{t.chars ? "沒有過長句。" : "尚無正文可檢查。"}</p> : (
          <ul className="max-h-80 divide-y divide-line overflow-y-auto">
            {r.long_sentences.map((s, i) => (
              <li key={i} className="flex gap-3 py-1.5">
                <span className="w-12 shrink-0 text-warn tabular-nums">{s.length} 字</span>
                <Link className="min-w-0 break-all text-brand underline underline-offset-2" to={at(s)}><Rich text={s.excerpt} /></Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
