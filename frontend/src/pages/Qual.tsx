import { useState } from "react"
import { useSearchParams } from "react-router-dom"
import { CodeTree } from "@/components/qual/CodeTree"
import { Coder } from "@/components/qual/Coder"
import { ImportDialog } from "@/components/qual/Import"
import { EditTranscript } from "@/components/qual/EditTranscript"
import { Memos } from "@/components/qual/Memos"
import { Quality, Steps, type Overview } from "@/components/qual/Quality"
import { Quotes } from "@/components/qual/Quotes"
import { Search } from "@/components/qual/Search"
import { Tables } from "@/components/qual/Tables"
import { SOURCES, type Code, type Coding, type Transcript, type TranscriptRow } from "@/components/qual/util"
import { Load, Page } from "@/components/shared"
import { Button, Checkbox, Confirm, Empty, Notice, Select, Table, Tabs } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"

export default function Qual() {
  const rows = useGet<TranscriptRow[]>("/transcripts")
  const codes = useGet<Code[]>("/codes")
  const [sp, setSp] = useSearchParams()
  const tab = sp.get("tab") ?? "list"
  const setTab = (v: string) => setSp({ tab: v }, { replace: true })
  const [picked, setPicked] = useState<number | null>(null)
  const [importing, setImporting] = useState(false)
  const [del, setDel] = useState<TranscriptRow | null>(null)
  const current = rows.data?.find((r) => r.id === picked)?.id ?? rows.data?.[0]?.id
  const [edit, setEdit] = useState<TranscriptRow | null>(null)
  const [second, setSecond] = useState(false)
  const overview = useGet<Overview>("/qual/overview")
  const other = useGet<Coding[]>(second && current ? `/transcripts/${current}/second` : null)
  const t = useGet<Transcript>(current ? `/transcripts/${current}` : null)
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/transcripts/${id}` }), { success: "已刪除逐字稿" })
  const open = (id: number) => { setPicked(id); setTab("code") }

  return (
    <Page title="質性分析" sub="把訪談、觀察和札記標上編碼，整理成主題，再做成論文的表。" actions={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>}>
      <Tabs value={tab} onValueChange={setTab} tabs={[
        {
          value: "list", label: "資料", content: (<div className="space-y-4">
            <Load q={overview}>{(o) => <Steps steps={o.steps} go={setTab} />}</Load>
            <Load q={rows}>{(list) => !list.length ? <Empty title="還沒有逐字稿" action={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>}>貼上文字或選擇 .txt 檔。</Empty> : (
              <Table>
                <thead><tr><th>標題</th><th>類型</th><th>代號</th><th>日期</th><th>字數</th><th>編碼數</th><th><span className="sr-only">操作</span></th></tr></thead>
                <tbody>{list.map((r) => (
                  <tr key={r.id}>
                    <td className="min-w-40">{r.title}</td><td className="whitespace-nowrap">{SOURCES[r.attributes.kind] ?? "訪談"}</td><td>{r.participant || "—"}</td><td className="whitespace-nowrap">{r.attributes.date || "—"}</td><td className="tabular-nums">{r.length}</td><td className="tabular-nums">{r.coding_count}</td>
                    <td><div className="flex justify-end gap-2"><Button size="sm" variant="outline" onClick={() => open(r.id)}>編碼</Button><Button size="sm" variant="outline" onClick={() => setEdit(r)}>背景</Button><Button size="sm" variant="danger" onClick={() => setDel(r)}>刪除</Button></div></td>
                  </tr>
                ))}</tbody>
              </Table>
            )}</Load>
          </div>),
        },
        {
          value: "code", label: "編碼", content: (
            <Load q={codes}>{(cs) => (
              <div className="grid items-start gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
                <div className="min-w-0 space-y-3">
                  {!!rows.data?.length && <Select aria-label="選擇逐字稿" value={current} onChange={(e) => setPicked(Number(e.target.value))}>
                    {rows.data.map((r) => <option key={r.id} value={r.id}>{r.title}{r.participant && `（${r.participant}）`}</option>)}
                  </Select>}
                  <Checkbox checked={second} onCheckedChange={setSecond} label="第二位編碼者" />
                  {second && <Notice tone="neutral">請另一個人在這裡標同一份資料。看不到第一位標了什麼，標完到「檢查」分頁看兩人像不像。</Notice>}
                  <CodeTree codes={cs} />
                </div>
                {current ? <Load q={t}>{(data) => second
                  ? <Load q={other}>{(codings) => <Coder key={`${data.id}-2`} second t={{ ...data, codings }} codes={cs} />}</Load>
                  : <Coder key={data.id} t={data} codes={cs} />}</Load>
                  : <Empty title="還沒有逐字稿" action={<Button onClick={() => setImporting(true)}>匯入逐字稿</Button>} />}
              </div>
            )}</Load>
          ),
        },
        { value: "quotes", label: "引述彙整", content: <Load q={codes}>{(cs) => <Quotes codes={cs} />}</Load> },
        { value: "search", label: "找文字", content: <Load q={codes}>{(cs) => <Search codes={cs} />}</Load> },
        { value: "tables", label: "表格", content: <Tables /> },
        { value: "memos", label: "研究手札", content: <Load q={codes}>{(cs) => <Memos codes={cs} transcripts={rows.data ?? []} />}</Load> },
        { value: "check", label: "檢查", content: <Load q={overview}>{(o) => <Quality checks={o.checks} />}</Load> },
      ]} />
      <ImportDialog open={importing} onOpenChange={setImporting} onSaved={open} />
      {edit && <EditTranscript key={edit.id} row={edit} onClose={() => setEdit(null)} />}
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除逐字稿" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        「{del?.title}」及其 {del?.coding_count} 筆編碼會永久刪除。
      </Confirm>
    </Page>
  )
}
