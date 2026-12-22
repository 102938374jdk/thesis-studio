import { Trash2, Upload } from "lucide-react"
import { useRef, useState, type FormEvent } from "react"
import { Load } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Confirm, Empty, Field, Input, Select, Table } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"
import { nf } from "@/lib/utils"
import { ColumnPicker, type Column, type Dataset, type Transform } from "./common"

const DTYPE = { numeric: "數值", text: "文字", datetime: "日期" }
const TYPES: Record<string, string> = { reverse: "反向計分", mean: "平均", sum: "加總", difference: "差異分數", center: "中心化", recode: "重新編碼（分組）", standardize: "標準化（z 分數）", exclude: "排除資料" }
const HELP: Record<string, string> = {
  reverse: "反向題用：讓分數方向和其他題一致。",
  mean: "把同一面向的幾題平均成一個分數。",
  sum: "把幾題加成總分。",
  difference: "例如後測減前測，得到進步分數。",
  center: "每個分數減掉平均，常用在交互作用分析前。",
  recode: "把原本的值分成新的類別，例如分數分高低組、合併人數少的選項。",
  standardize: "換算成「離平均幾個標準差」，方便比較不同量尺的分數。",
  exclude: "把無效問卷排除在分析外。原始檔不會更動，刪除這個步驟就還原。已合成或標準化的欄位若要不含這些人，請先做排除。",
}
const OPS: Record<string, string> = { eq: "等於", ne: "不等於", lt: "小於", le: "小於或等於", gt: "大於", ge: "大於或等於", missing: "是空白（沒填）" }
const ROW = "__row__"
type Step = Transform & { rules?: string; op?: string; value?: string }

const describe = (t: Step) =>
  t.type === "recode" ? `${t.name} = ${t.column} 重新編碼（${t.rules}）`
    : t.type === "standardize" ? `${t.name} = ${t.column} 的 z 分數`
    : t.type === "exclude" ? `排除「${t.column === ROW ? "第幾筆" : t.column}」${OPS[t.op ?? ""]}${t.op === "missing" ? "" : ` ${t.value}`}的資料`
    : t.type === "reverse" ? `${t.columns?.join("、")}（量尺 ${t.min}–${t.max}）`
    : t.type === "difference" ? `${t.name} = ${t.minuend} − ${t.subtrahend}`
      : t.type === "center" ? `${t.name} = ${t.column} 中心化`
        : `${t.name} = ${t.columns?.join("、")}`

export function Datasets({ datasets, selected, onSelect }: { datasets: Dataset[]; selected?: Dataset; onSelect: (id: number) => void }) {
  const [name, setName] = useState("")
  const [del, setDel] = useState<Dataset>()
  const file = useRef<HTMLInputElement>(null)
  const upload = useSend<FormData, Dataset>((body) => ({ method: "POST", path: "/datasets", body }), {
    success: "資料集已上傳",
    onSuccess: (d) => { onSelect(d.id); setName(""); if (file.current) file.current.value = "" },
  })
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/datasets/${id}` }), { success: "資料集已刪除" })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const f = file.current?.files?.[0]
    if (!f) return
    const body = new FormData()
    body.append("file", f)
    body.append("name", name)
    upload.mutate(body)
  }

  return (
    <div className="space-y-4">
      <Card>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <Field label="資料檔" hint="csv、xlsx、xls、sav，上限 30 MB" className="min-w-0 flex-1 basis-60">
            <input ref={file} type="file" accept=".csv,.xlsx,.xls,.sav" required className="block w-full text-[13px]" />
          </Field>
          <Field label="名稱（可留空）" hint="預設用檔名" className="min-w-0 flex-1 basis-48"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Button type="submit" loading={upload.isPending}><Upload />上傳</Button>
        </form>
      </Card>

      {!datasets.length ? <Empty title="還沒有資料集">上傳問卷或實驗資料後，就能做轉換與分析。樣本數估算不需要資料，可直接到「執行分析」。</Empty> : (
        <Card>
          <CardTitle actions={selected && <Button variant="danger" size="sm" onClick={() => setDel(selected)}><Trash2 />刪除資料集</Button>}>資料集</CardTitle>
          <Select aria-label="目前資料集" value={selected?.id} onChange={(e) => onSelect(Number(e.target.value))} className="max-w-md">
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}（{nf(d.n_rows)} 筆、{d.columns.length} 欄）</option>)}
          </Select>
        </Card>
      )}

      {selected && <Detail key={selected.id} ds={selected} />}

      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(undefined)} title="刪除資料集" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        確定刪除「{del?.name}」？資料檔會一併移除，無法復原。
      </Confirm>
    </div>
  )
}

function Detail({ ds }: { ds: Dataset }) {
  const [delStep, setDelStep] = useState<number>()
  const preview = useGet<{ columns: string[]; rows: Record<string, unknown>[]; total: number }>(`/datasets/${ds.id}/preview?limit=50`)
  const removeStep = useSend<number>((i) => ({ method: "DELETE", path: `/datasets/${ds.id}/transforms/${i}` }), { success: "已刪除轉換步驟" })
  return (
    <>
      <Card>
        <CardTitle sub="轉換只影響分析用的資料，原始檔不變；反向計分會產生「欄名_r」新欄。">資料轉換</CardTitle>
        <TransformForm ds={ds} />
        {ds.transforms.length > 0 && (
          <ul className="mt-4 divide-y divide-line border-t border-line">
            {ds.transforms.map((t, i) => (
              <li key={i} className="flex items-start gap-2 py-2">
                <Badge tone="brand">{TYPES[t.type] ?? t.type}</Badge>
                <span className="min-w-0 flex-1 text-[13px] break-all">{describe(t)}</span>
                <Button variant="ghost" size="icon" aria-label={`刪除第 ${i + 1} 個轉換`} onClick={() => setDelStep(i)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <CardTitle>欄位摘要</CardTitle>
        <div className="max-h-96 overflow-y-auto">
          <Table>
            <thead><tr><th>欄位</th><th>類型</th><th>缺失</th><th>相異值</th><th>最小</th><th>最大</th></tr></thead>
            <tbody>{ds.columns.map((c) => (
              <tr key={c.name}>
                <td className="min-w-32 break-all">{c.name}{c.label && <span className="block text-xs text-muted">{c.label}</span>}</td>
                <td className="whitespace-nowrap">{DTYPE[c.dtype]}</td><td className={c.missing ? "text-warn" : undefined}>{c.missing}</td><td>{c.unique}</td>
                <td className="whitespace-nowrap">{cell(c.min)}</td><td className="whitespace-nowrap">{cell(c.max)}</td>
              </tr>
            ))}</tbody>
          </Table>
        </div>
      </Card>
      <Card>
        <Load q={preview}>{(p) => (
          <>
            <CardTitle sub={`顯示前 ${p.rows.length} 筆，共 ${nf(p.total)} 筆（已套用轉換）`}>資料預覽</CardTitle>
            <div className="max-h-96 overflow-auto">
              <table className="w-full border-collapse text-[13px] whitespace-nowrap">
                <thead><tr>{p.columns.map((c) => <th key={c} className="sticky top-0 bg-sunken px-2.5 py-1.5 text-left font-medium">{c}</th>)}</tr></thead>
                <tbody>{p.rows.map((r, i) => <tr key={i} className="border-t border-line">{p.columns.map((c) => <td key={c} className="max-w-64 truncate px-2.5 py-1">{cell(r[c])}</td>)}</tr>)}</tbody>
              </table>
            </div>
          </>
        )}</Load>
      </Card>
      <Confirm open={delStep !== undefined} onOpenChange={(o) => !o && setDelStep(undefined)} title="刪除轉換步驟" confirmLabel="刪除" onConfirm={() => delStep !== undefined && removeStep.mutate(delStep)}>
        這個步驟產生的欄位會一併移除。
      </Confirm>
    </>
  )
}

const cell = (v: unknown) => (v == null ? "—" : typeof v === "number" ? String(Number(v.toFixed(3))) : String(v))

function TransformForm({ ds }: { ds: Dataset }) {
  const [type, setType] = useState("reverse")
  const [cols, setCols] = useState<string[]>([])
  const [v, setV] = useState<Record<string, string>>({ min: "1", max: "5" })
  const numeric = ds.columns.filter((c) => c.dtype === "numeric")
  const add = useSend<Record<string, unknown>>((body) => ({ method: "POST", path: `/datasets/${ds.id}/transforms`, body }), {
    success: "已套用轉換",
    onSuccess: () => { setCols([]); setV({ min: "1", max: "5" }) },
  })
  const bind = (k: string) => ({ value: v[k] ?? "", onChange: (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value }) })
  const multi = type === "reverse" || type === "mean" || type === "sum"

  const submit = (e: FormEvent) => {
    e.preventDefault()
    add.mutate(type === "reverse" ? { type, columns: cols, min: Number(v.min), max: Number(v.max) }
      : type === "difference" ? { type, name: v.name, minuend: v.minuend, subtrahend: v.subtrahend }
        : type === "center" || type === "standardize" ? { type, name: v.name, column: v.column }
        : type === "recode" ? { type, name: v.name, column: v.column, rules: v.rules }
        : type === "exclude" ? { type, column: v.column, op: v.op, value: v.op === "missing" ? undefined : v.value }
          : { type, name: v.name, columns: cols, min_valid: v.min_valid ? Number(v.min_valid) : undefined })
  }

  const colSelect = (k: string, label: string, list: Column[] = numeric) => (
    <Field label={label}>
      <Select {...bind(k)} required><option value="">請選擇欄位</option>{list.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}</Select>
    </Field>
  )

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="轉換類型">
          <Select value={type} onChange={(e) => { setType(e.target.value); setCols([]) }}>{Object.entries(TYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        </Field>
        {type === "reverse" && <>
          <Field label="量尺最小值"><Input type="number" step="any" required {...bind("min")} /></Field>
          <Field label="量尺最大值"><Input type="number" step="any" required {...bind("max")} /></Field>
        </>}
        {type !== "reverse" && type !== "exclude" && <Field label="新欄位名稱"><Input required {...bind("name")} /></Field>}
        {(type === "mean" || type === "sum") && <Field label="最少有效題數" hint="留空代表全部都要作答"><Input type="number" min={1} {...bind("min_valid")} /></Field>}
        {type === "difference" && <>{colSelect("minuend", "被減欄位（如後測）")}{colSelect("subtrahend", "減去欄位（如前測）")}</>}
        {(type === "center" || type === "standardize") && colSelect("column", "欄位")}
        {type === "recode" && <>
          {colSelect("column", "原本的欄位", ds.columns)}
          <Field label="規則" hint="例：1-3=低; 4-5=高　或　七年級,八年級=低年段; 其他=缺失"><Input required {...bind("rules")} /></Field>
        </>}
        {type === "exclude" && <>
          <Field label="看哪一欄">
            <Select {...bind("column")} required>
              <option value="">請選擇</option><option value={ROW}>第幾筆（資料健檢列出的號碼）</option>
              {ds.columns.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
            </Select>
          </Field>
          <Field label="條件"><Select {...bind("op")} required><option value="">請選擇</option>{Object.entries(OPS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          {v.op !== "missing" && <Field label="值" hint="「等於／不等於」可填多個，用頓號或逗號分開"><Input required {...bind("value")} /></Field>}
        </>}
      </div>
      <p className="text-xs text-muted">{HELP[type]}</p>
      {multi && <ColumnPicker columns={numeric} value={cols} onChange={setCols} />}
      <Button type="submit" loading={add.isPending} disabled={multi && !cols.length}>套用轉換</Button>
    </form>
  )
}
