import { useState } from "react"
import { Checkbox, Input } from "@/components/ui"

export interface Column { name: string; dtype: "numeric" | "text" | "datetime"; missing: number; unique: number; min: number | string | null; max: number | string | null; label: string }
export interface Transform { type: string; name?: string; columns?: string[]; column?: string; minuend?: string; subtrahend?: string; min?: number; max?: number }
export interface Dataset { id: number; name: string; file_name: string; n_rows: number; columns: Column[]; transforms: Transform[]; created_at: string }

/** 可搜尋的欄位勾選清單 */
export function ColumnPicker({ columns, value, onChange }: { columns: Column[]; value: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState("")
  const shown = columns.filter((c) => `${c.name} ${c.label}`.toLowerCase().includes(q.trim().toLowerCase()))
  const link = "text-brand underline underline-offset-2"
  return (
    <div className="rounded-md border border-line p-2">
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜尋欄位" aria-label="搜尋欄位" className="h-8" />
      <div className="my-1.5 flex flex-wrap gap-x-3 text-xs">
        <span className="text-muted">已選 {value.length}</span>
        <button type="button" className={link} onClick={() => onChange([...new Set([...value, ...shown.map((c) => c.name)])])}>全選{q && "搜尋結果"}</button>
        <button type="button" className={link} onClick={() => onChange([])}>清除</button>
      </div>
      <div className="max-h-44 space-y-1 overflow-y-auto">
        {shown.map((c) => (
          <div key={c.name} className="min-w-0 break-all">
            <Checkbox checked={value.includes(c.name)} onCheckedChange={(on) => onChange(on ? [...value, c.name] : value.filter((x) => x !== c.name))}
              label={<>{c.name}{c.label && <span className="text-muted">（{c.label}）</span>}</>} />
          </div>
        ))}
        {!shown.length && <p className="text-xs text-muted">沒有符合的欄位</p>}
      </div>
    </div>
  )
}
