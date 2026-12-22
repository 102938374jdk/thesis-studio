import { Plus, Trash2 } from "lucide-react"
import { useState } from "react"
import { Button, Dialog, Field, Input, Select } from "@/components/ui"
import { useSend } from "@/lib/api"
import { SOURCES, type TranscriptRow } from "./util"

const FIXED = ["kind", "date", "place", "minutes"]
const COMMON = ["性別", "年齡", "學歷", "職稱", "年資"]

/** 資料背景；自訂欄位會成為「受訪者一覽表」的欄 */
export function EditTranscript({ row, onClose }: { row: TranscriptRow; onClose: () => void }) {
  const a = row.attributes
  const [v, setV] = useState({ title: row.title, participant: row.participant, kind: a.kind || "interview", date: a.date ?? "", place: a.place ?? "", minutes: a.minutes ?? "" })
  const [extra, setExtra] = useState(() => {
    const own = Object.entries(a).filter(([k]) => !FIXED.includes(k))
    return own.length ? own : COMMON.map((k): [string, string] => [k, ""])
  })
  const save = useSend<void>(() => {
    const { title, participant, ...fixed } = v
    const own = Object.fromEntries(extra.map(([k, x]) => [k.trim(), x.trim()]).filter(([k, x]) => k && x && !FIXED.includes(k)))
    return { method: "PATCH", path: `/transcripts/${row.id}`, body: { title, participant, attributes: { ...own, ...fixed } } }
  }, { success: "已儲存", onSuccess: onClose })
  const bind = (k: keyof typeof v) => ({ value: v[k], onChange: (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value }) })
  const put = (i: number, pair: [string, string]) => setExtra(extra.map((x, j) => (j === i ? pair : x)))
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="資料背景" description="會用來做受訪者一覽表和引述的出處編號。請用代號，不要寫真名。">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="標題"><Input required {...bind("title")} /></Field>
          <Field label="代號"><Input placeholder="例：T01" {...bind("participant")} /></Field>
          <Field label="這是什麼資料？"><Select {...bind("kind")}>{Object.entries(SOURCES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          <Field label="日期"><Input type="date" {...bind("date")} /></Field>
          <Field label="地點"><Input placeholder="例：學校會議室" {...bind("place")} /></Field>
          <Field label="時間（分鐘）"><Input type="number" min={0} {...bind("minutes")} /></Field>
        </div>
        <p className="text-[13px] font-medium">背景（空白的不會出現在表裡）</p>
        {extra.map(([k, x], i) => (
          <div key={i} className="flex gap-2">
            <Input aria-label="項目名稱" className="w-32 shrink-0" value={k} onChange={(e) => put(i, [e.target.value, x])} />
            <Input aria-label={k || "內容"} className="min-w-0 flex-1" value={x} onChange={(e) => put(i, [k, e.target.value])} />
            <Button size="icon" variant="ghost" aria-label={`移除${k}`} onClick={() => setExtra(extra.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
        ))}
        <div className="flex justify-between gap-2">
          <Button variant="outline" size="sm" onClick={() => setExtra([...extra, ["", ""]])}><Plus />新增項目</Button>
          <Button type="submit" loading={save.isPending}>儲存</Button>
        </div>
      </form>
    </Dialog>
  )
}
