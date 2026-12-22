import { useState } from "react"
import { CodeTree } from "@/components/qual/CodeTree"
import { Coder } from "@/components/qual/Coder"
import { ImportDialog } from "@/components/qual/Import"
import { Quotes } from "@/components/qual/Quotes"
import type { Code, Transcript, TranscriptRow } from "@/components/qual/util"
import { Load, Page } from "@/components/shared"
import { Button, Confirm, Empty, Select, Table, Tabs } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"

export default function Qual() {
  const rows = useGet<TranscriptRow[]>("/transcripts")
  const codes = useGet<Code[]>("/codes")
  const [tab, setTab] = useState("list")
  const [picked, setPicked] = useState<number | null>(null)
  const [importing, setImporting] = useState(false)
  const [del, setDel] = useState<TranscriptRow | null>(null)
  const current = rows.data?.find((r) => r.id === picked)?.id ?? rows.data?.[0]?.id
  const t = useGet<Transcript>(current ? `/transcripts/${current}` : null)
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/transcripts/${id}` }), { success: "已刪除逐字稿" })
  const open = (id: number) => { setPicked(id); setTab("code") }

  return (
    <Page title="質性分析" sub="匯入前先去識別化，再編碼、彙整引述。" actions={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>}>
      <Tabs value={tab} onValueChange={setTab} tabs={[
        {
          value: "list", label: "逐字稿", content: (
            <Load q={rows}>{(list) => !list.length ? <Empty title="還沒有逐字稿" action={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>}>貼上文字或選擇 .txt 檔。</Empty> : (
              <Table>
                <thead><tr><th>標題</th><th>受訪者</th><th>字數</th><th>編碼數</th><th><span className="sr-only">操作</span></th></tr></thead>
                <tbody>{list.map((r) => (
                  <tr key={r.id}>
                    <td className="min-w-40">{r.title}</td><td>{r.participant || "—"}</td><td className="tabular-nums">{r.length}</td><td className="tabular-nums">{r.coding_count}</td>
                    <td><div className="flex justify-end gap-2"><Button size="sm" variant="outline" onClick={() => open(r.id)}>編碼</Button><Button size="sm" variant="danger" onClick={() => setDel(r)}>刪除</Button></div></td>
                  </tr>
                ))}</tbody>
              </Table>
            )}</Load>
          ),
        },
        {
          value: "code", label: "編碼", content: (
            <Load q={codes}>{(cs) => (
              <div className="grid items-start gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
                <div className="min-w-0 space-y-3">
                  {!!rows.data?.length && <Select aria-label="選擇逐字稿" value={current} onChange={(e) => setPicked(Number(e.target.value))}>
                    {rows.data.map((r) => <option key={r.id} value={r.id}>{r.title}{r.participant && `（${r.participant}）`}</option>)}
                  </Select>}
                  <CodeTree codes={cs} />
                </div>
                {current ? <Load q={t}>{(data) => <Coder key={data.id} t={data} codes={cs} />}</Load>
                  : <Empty title="還沒有逐字稿" action={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>} />}
              </div>
            )}</Load>
          ),
        },
        { value: "quotes", label: "引述彙整", content: <Load q={codes}>{(cs) => <Quotes codes={cs} />}</Load> },
      ]} />
      <ImportDialog open={importing} onOpenChange={setImporting} onSaved={open} />
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除逐字稿" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        「{del?.title}」及其 {del?.coding_count} 筆編碼會永久刪除。
      </Confirm>
    </Page>
  )
}
