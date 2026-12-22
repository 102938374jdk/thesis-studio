import { Copy } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { Load } from "@/components/shared"
import { Button, Card, CardTitle, Checkbox, Empty, Field, Select, Table } from "@/components/ui"
import { useGet } from "@/lib/api"
import { flatten, indent, type Code } from "./util"

interface Quote { id: number; quote: string; title: string; participant: string; code_name: string; memo: string; ref: string }
interface Matrix { codes: { id: number; name: string }[]; transcripts: { id: number; title: string; participant: string }[]; matrix: number[][] }

const copy = (text: string) => navigator.clipboard.writeText(text).then(() => toast.success("已複製"), () => toast.error("無法存取剪貼簿"))

export function Quotes({ codes }: { codes: Code[] }) {
  const [code, setCode] = useState("")
  const [children, setChildren] = useState(true)
  const [withRef, setWithRef] = useState(true)
  const cite = (q: Quote) => `「${q.quote}」（${withRef ? q.ref : q.participant || q.title}）`
  const quotes = useGet<Quote[]>(`/quotes?include_children=${children}${code && `&code_id=${code}`}`)
  const matrix = useGet<Matrix>("/code-matrix")
  return (
    <div className="space-y-4">
      <Card>
        <CardTitle actions={<Button size="sm" variant="outline" disabled={!quotes.data?.length} onClick={() => copy(quotes.data!.map(cite).join("\n"))}><Copy />複製全部</Button>}>引述</CardTitle>
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <Field label="依編碼篩選"><Select value={code} onChange={(e) => setCode(e.target.value)}>
            <option value="">全部編碼</option>
            {flatten(codes).map(({ code: c, depth }) => <option key={c.id} value={c.id}>{indent(depth)}{c.name}</option>)}
          </Select></Field>
          <Checkbox checked={children} onCheckedChange={setChildren} label="包含子編碼" />
          <Checkbox checked={withRef} onCheckedChange={setWithRef} label="附出處編號" />
        </div>
        {withRef && <p className="mb-2 text-[13px] text-muted">編號是「資料類型-代號-日期-第幾段」，段號和匯出的逐字稿附錄相同。</p>}
        <Load q={quotes}>{(list) => !list.length ? <Empty title="沒有引述">先在「編碼」分頁標記逐字稿。</Empty> : (
          <ul>{list.map((q) => (
            <li key={q.id} className="flex items-start gap-2 border-t border-line py-2">
              <div className="min-w-0 flex-1 break-words">
                <p>{cite(q)}</p>
                <p className="text-[13px] text-muted">{q.code_name}／{q.title}{q.memo && `／備註：${q.memo}`}</p>
              </div>
              <Button size="icon" variant="ghost" aria-label="複製引述" onClick={() => copy(cite(q))}><Copy /></Button>
            </li>
          ))}</ul>
        )}</Load>
      </Card>
      <Card>
        <CardTitle sub="各受訪者在每個編碼出現的次數">編碼×受訪者矩陣</CardTitle>
        <Load q={matrix}>{(m) => !m.codes.length || !m.transcripts.length ? <p className="text-muted">需要至少一個編碼與一份逐字稿。</p> : (
          <Table>
            <thead><tr><th>編碼</th>{m.transcripts.map((t) => <th key={t.id} title={t.title}>{t.participant || t.title}</th>)}</tr></thead>
            <tbody>{m.codes.map((c, i) => (
              <tr key={c.id}><td>{c.name}</td>{m.matrix[i].map((n, j) => <td key={j} className={n ? "font-medium tabular-nums" : "text-muted tabular-nums"}>{n}</td>)}</tr>
            ))}</tbody>
          </Table>
        )}</Load>
      </Card>
    </div>
  )
}
