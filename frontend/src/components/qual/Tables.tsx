import { Download } from "lucide-react"
import { useState } from "react"
import { ApaTable, Rich } from "@/components/shared"
import { Button, Card, CardTitle, Notice } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"
import type { AnalysisResult } from "@/lib/types"
import { cn } from "@/lib/utils"

const KINDS: [string, string, string][] = [
  ["themes", "主題、類別與編碼", "第四章最重要的一張，附代表引述"], ["participants", "受訪者與資料一覽", "放第三章「研究對象」"],
  ["codebook", "編碼簿", "每個編碼的定義與例句，常放附錄"], ["sources", "各主題的資料來源", "看每個主題有沒有不同資料互相印證"],
  ["paradigm", "主軸編碼典範模式", "用紮根理論才需要"], ["saturation", "編碼飽和情形", "說明為什麼訪談到這裡就夠了"], ["agreement", "編碼一致性", "兩位編碼者標得像不像"],
]
const FILES: [string, string][] = [["transcripts", "逐字稿附錄（有段號）"], ["coded", "全部編碼段落（Excel 可開）"]]

export function Tables() {
  const { base } = useProject()
  const [kind, setKind] = useState("themes")
  const q = useGet<AnalysisResult>(`/qual/tables/${kind}`)
  const save = useSend<void>(() => ({ method: "POST", path: "/qual/tables", body: { kind } }), { success: "已存起來。到「寫作」按「插入分析表」就能放進論文" })
  const link = (k: string, label: string) => <Button key={k} asChild size="sm" variant="outline"><a href={`/api${base}/qual/export/${k}`}><Download />{label}</a></Button>
  return (
    <div className="space-y-4">
      <div className="grid items-start gap-4 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-1">{KINDS.map(([k, l, use]) => (
          <li key={k}><button type="button" aria-current={k === kind} onClick={() => setKind(k)}
            className={cn("h-full w-full rounded-md border border-line bg-surface px-3 py-2 text-left hover:border-brand", k === kind && "border-brand bg-brand-soft")}>
            <span className="block font-medium">{l}</span><span className="block text-[13px] text-muted">{use}</span>
          </button></li>
        ))}</ul>
        <Card className="min-w-0">
          <CardTitle sub="內容改了要再按一次「存起來」，論文裡的表才會更新。" actions={q.data && !q.error && <>
            {link(kind, "Word")}<Button size="sm" loading={save.isPending} onClick={() => save.mutate()}>存起來</Button>
          </>}>{KINDS.find(([k]) => k === kind)![1]}</CardTitle>
          {q.error ? <Notice tone="neutral">{q.error.message}。</Notice> : q.data && <>
            {q.data.tables.map((t, i) => <ApaTable key={i} table={t} />)}
            {q.data.text && <p className="mt-4 font-manuscript leading-loose"><Rich text={q.data.text} /></p>}
          </>}
        </Card>
      </div>
      <Card><CardTitle sub="附錄或另外備份用。">其他匯出</CardTitle><div className="flex flex-wrap gap-2">{FILES.map(([k, l]) => link(k, l))}</div></Card>
    </div>
  )
}
