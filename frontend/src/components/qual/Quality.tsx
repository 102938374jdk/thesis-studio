import { Circle, CircleCheck } from "lucide-react"
import { Load } from "@/components/shared"
import { Card, CardTitle, Notice, Table } from "@/components/ui"
import { useGet } from "@/lib/api"

interface Item { title: string; done: boolean; detail: string }
export interface Overview { steps: (Item & { tab: string })[]; checks: (Item & { term: string })[] }
interface Agreement {
  transcripts: { id: number; name: string }[]; units: number; agree: number | null; reliability: number | null; kappa: number | null
  codes: { code_id: number; name: string; first: number; second: number; both: number; agree: number; kappa: number | null }[]
  differences: { ref: string; quote: string; code: string; only: "first" | "second" }[]
}
const n2 = (v: number | null) => (v === null ? "—" : v.toFixed(2))
const Mark = ({ done }: { done: boolean }) => done ? <CircleCheck aria-label="完成" className="mt-0.5 size-4 shrink-0 text-ok" /> : <Circle aria-label="還沒" className="mt-0.5 size-4 shrink-0 text-muted" />

export function Steps({ steps, go }: { steps: Overview["steps"]; go: (tab: string) => void }) {
  return (
    <Card>
      <CardTitle sub="照順序做就好，可以隨時回頭改。">質性分析怎麼做</CardTitle>
      <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{steps.map((s, i) => (
        <li key={s.title}><button type="button" onClick={() => go(s.tab)} className="flex h-full w-full gap-2 rounded-md border border-line px-3 py-2.5 text-left hover:border-brand hover:bg-brand-soft">
          <Mark done={s.done} /><span className="min-w-0"><span className="block font-medium">{i + 1}. {s.title}</span><span className="block text-[13px] text-muted">{s.detail}</span></span>
        </button></li>
      ))}</ol>
    </Card>
  )
}

export function Quality({ checks }: { checks: Overview["checks"] }) {
  const agree = useGet<Agreement>("/qual/agreement")
  const sat = useGet<{ id: number; name: string; codes: number; new: number; total: number; new_names: string[] }[]>("/qual/saturation")
  const co = useGet<{ a: string; b: string; n: number }[]>("/qual/cooccurrence")
  return (
    <div className="space-y-4">
      <Card>
        <CardTitle sub="口試常問「怎麼知道你的分析可信？」不必每項都做，和指導教授討論選幾項。">可信度檢查</CardTitle>
        <ul className="grid gap-x-6 lg:grid-cols-2">{checks.map((c) => (
          <li key={c.term} className="flex gap-2 border-t border-line py-2"><Mark done={c.done} />
            <div className="min-w-0"><p className="font-medium">{c.title}<span className="ml-2 text-[13px] font-normal text-muted">論文寫法：{c.term}</span></p><p className="text-[13px] text-muted">{c.detail}</p></div>
          </li>
        ))}</ul>
      </Card>
      <Card>
        <CardTitle sub="在「編碼」分頁勾「第二位編碼者」，請另一個人標同一份資料。">兩個人標得像不像</CardTitle>
        <Load q={agree}>{(a) => a.agree === null ? <p className="text-muted">還沒有第二位編碼者的資料。</p> : <>
          <Notice tone={a.agree >= 0.8 ? "ok" : "warn"}>
            相互同意度 {n2(a.agree)}，信度 {n2(a.reliability)}，κ {n2(a.kappa)}。{a.agree >= 0.8 ? "兩人標得很像。" : "兩人標法還有落差：看下面不一樣的句子，討論後把編碼定義寫清楚，再標一次。"}
          </Notice>
          <div className="mt-3"><Table>
            <thead><tr><th>編碼</th><th>第一位</th><th>第二位</th><th>一致</th><th>相互同意度</th><th>κ</th></tr></thead>
            <tbody>{a.codes.map((c) => <tr key={c.code_id}><td>{c.name}</td><td>{c.first}</td><td>{c.second}</td><td>{c.both}</td><td>{n2(c.agree)}</td><td>{n2(c.kappa)}</td></tr>)}</tbody>
          </Table></div>
          {a.differences.length > 0 && <details className="mt-3"><summary className="cursor-pointer text-[13px] text-muted hover:text-ink">標得不一樣的句子（{a.differences.length}）</summary>
            <ul className="mt-2 max-h-96 overflow-y-auto">{a.differences.map((d, i) => <li key={i} className="border-t border-line py-2"><p>「{d.quote}」</p><p className="text-[13px] text-muted">{d.ref}／只有第{d.only === "first" ? "一" : "二"}位標了「{d.code}」</p></li>)}</ul>
          </details>}
        </>}</Load>
      </Card>
      <Card>
        <CardTitle sub="依日期排列。後面幾份都沒有新編碼，代表訪談大致夠了；還是要由你判斷內容夠不夠深。">再訪談還有沒有新東西</CardTitle>
        <Load q={sat}>{(rows) => !rows.length ? <p className="text-muted">還沒有編碼過的資料。</p> : <Table>
          <thead><tr><th>順序</th><th>資料</th><th>新出現</th><th>累計</th><th>新的編碼</th></tr></thead>
          <tbody>{rows.map((r, i) => <tr key={r.id}><td>{i + 1}</td><td>{r.name}</td><td>{r.new}</td><td>{r.total}</td><td className="min-w-40">{r.new_names.join("、") || "—"}</td></tr>)}</tbody>
        </Table>}</Load>
      </Card>
      <Card>
        <CardTitle sub="同一段話同時標了兩個編碼的次數。常常一起出現的，可能要歸成一類，或有前因後果。">常一起出現的編碼</CardTitle>
        <Load q={co}>{(rows) => !rows.length ? <p className="text-muted">還沒有重疊的編碼。</p> : <Table>
          <thead><tr><th>編碼</th><th>編碼</th><th>次數</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={`${r.a}-${r.b}`}><td>{r.a}</td><td>{r.b}</td><td>{r.n}</td></tr>)}</tbody>
        </Table>}</Load>
      </Card>
    </div>
  )
}
