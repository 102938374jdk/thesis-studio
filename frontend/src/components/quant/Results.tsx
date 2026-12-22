import { CircleCheck, CircleX, Copy, Trash2, TriangleAlert } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { Figure } from "@/components/Figure"
import { ApaTable, Load, Rich } from "@/components/shared"
import { Button, Card, CardTitle, Confirm, Empty, Notice } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"
import type { Analysis, AnalysisResult } from "@/lib/types"
import { cn } from "@/lib/utils"

export function Results({ selected, onSelect }: { selected?: number; onSelect: (id?: number) => void }) {
  const q = useGet<Analysis[]>("/analyses")
  return (
    <Load q={q}>{(all) => {
      const list = all.filter((a) => !a.kind.startsWith("qual_")) // 質性的表在質性分析頁
      if (!list.length) return <Empty title="還沒有分析結果">到「執行分析」跑第一個分析，結果會保存在這裡。</Empty>
      const current = list.find((a) => a.id === selected) ?? list[0]
      return (
        <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <Card className="max-h-52 self-start overflow-y-auto p-2 lg:max-h-[70dvh]">
            <ul aria-label="歷次分析">
              {list.map((a) => (
                <li key={a.id}>
                  <button type="button" onClick={() => onSelect(a.id)} aria-current={a.id === current.id}
                    className={cn("block w-full rounded px-2 py-1.5 text-left hover:bg-brand-soft", a.id === current.id && "bg-brand-soft")}>
                    <span className="block truncate font-medium">{a.title}</span>
                    <span className="block text-xs text-muted">{a.created_at}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Detail key={current.id} a={current} onSelect={onSelect} />
        </div>
      )
    }}</Load>
  )
}

const STATUS = {
  fail: { label: "未通過", icon: CircleX, cls: "border-mark/50 bg-mark-soft text-mark" },
  warn: { label: "需留意", icon: TriangleAlert, cls: "border-warn/40 bg-warn-soft text-warn" },
  pass: { label: "通過", icon: CircleCheck, cls: "border-line bg-surface text-ok" },
}

function Detail({ a, onSelect }: { a: Analysis; onSelect: (id?: number) => void }) {
  const [confirm, setConfirm] = useState(false)
  const remove = useSend<void>(() => ({ method: "DELETE", path: `/analyses/${a.id}` }), { success: "已刪除分析結果", onSuccess: () => onSelect(undefined) })
  const run = useSend<NonNullable<AnalysisResult["checks"][number]["alternative"]>, Analysis>(
    (alt) => ({ method: "POST", path: "/analyses", body: { dataset_id: a.dataset_id, kind: alt.kind, title: "", params: alt.params } }),
    { success: "替代分析完成", onSuccess: (r) => onSelect(r.id) })
  const r = a.result
  const order = { fail: 0, warn: 1, pass: 2 }
  const checks = [...(r.checks ?? [])].sort((x, y) => order[x.status] - order[y.status])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(r.text.replace(/\*([^*\n]+)\*/g, "$1"))
      toast.success("已複製文字敘述")
    } catch {
      toast.error("無法寫入剪貼簿，請手動選取文字複製")
    }
  }

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="min-w-0 text-base font-semibold break-words">{a.title}</h2>
        <Button variant="danger" size="sm" onClick={() => setConfirm(true)}><Trash2 />刪除</Button>
      </div>
      {a.plain && (
        <Card className="border-brand/40">
          <CardTitle>白話解讀</CardTitle>
          <p className="text-base font-semibold break-words">{a.plain.answer}</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 break-words">{a.plain.points.map((x, i) => <li key={i}>{x}</li>)}</ul>
          {a.plain.next && <p className="mt-2 break-words"><span className="font-medium">接下來：</span>{a.plain.next}</p>}
          <p className="mt-3 text-[13px] text-muted">這段是給你看懂用的；論文請用下方的表格和「APA 文字敘述」。</p>
        </Card>
      )}
      {checks.length > 0 && (
        <Card>
          <CardTitle>前提檢查</CardTitle>
          <ul className="space-y-2">
            {checks.map((c, i) => {
              const s = STATUS[c.status]
              return (
                <li key={i} className={cn("flex flex-wrap items-start gap-x-3 gap-y-2 rounded-md border px-3 py-2", s.cls)}>
                  <s.icon className="mt-0.5 size-4 shrink-0" />
                  <div className="min-w-0 flex-1 basis-52 text-ink">
                    <p className="font-medium">{c.name}<span className="ml-2 text-xs font-normal">{s.label}</span></p>
                    <p className="text-[13px]"><Rich text={c.detail} /></p>
                    {c.suggestion && <p className="text-[13px] text-muted">{c.suggestion}</p>}
                  </div>
                  {c.alternative && <Button size="sm" variant={c.status === "pass" ? "outline" : "default"} className="h-auto min-h-7.5 whitespace-normal"
                    loading={run.isPending && run.variables === c.alternative} onClick={() => run.mutate(c.alternative!)}>{c.alternative.label}</Button>}
                </li>
              )
            })}
          </ul>
        </Card>
      )}
      {r.tables?.length > 0 && <Card className="space-y-6">{r.tables.map((t, i) => <ApaTable key={i} table={t} />)}</Card>}
      {r.figures?.length > 0 && <Card><div className="grid gap-3 xl:grid-cols-2">{r.figures.map((f, i) => <Figure key={i} figure={f} />)}</div></Card>}
      {r.text ? (
        <Card>
          <CardTitle actions={<Button variant="outline" size="sm" onClick={copy}><Copy />複製</Button>}>APA 文字敘述</CardTitle>
          <p className="font-manuscript text-base leading-loose break-words whitespace-pre-wrap"><Rich text={r.text} /></p>
        </Card>
      ) : <Notice tone="neutral">這個分析沒有文字敘述。</Notice>}
      <Confirm open={confirm} onOpenChange={setConfirm} title="刪除分析結果" confirmLabel="刪除" onConfirm={() => remove.mutate()}>
        確定刪除「{a.title}」？引用它的聯合展示列會失去分析連結。
      </Confirm>
    </div>
  )
}
