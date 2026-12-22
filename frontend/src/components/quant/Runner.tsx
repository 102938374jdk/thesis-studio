import { useQuery } from "@tanstack/react-query"
import { ChevronLeft, Play, Plus, Trash2 } from "lucide-react"
import { useState, type FormEvent } from "react"
import { Load } from "@/components/shared"
import { Button, Card, CardTitle, Checkbox, Empty, Field, Input, Notice, Select } from "@/components/ui"
import { request, useSend } from "@/lib/api"
import type { Analysis } from "@/lib/types"
import { cn } from "@/lib/utils"
import { ColumnPicker, type Column, type Dataset } from "./common"
import { type Question, QUESTIONS } from "./questions"

interface Param {
  name: string; label: string; type: "column" | "columns" | "columns_group" | "number" | "select" | "text" | "boolean"
  required: boolean; default: unknown; options?: { value: string; label: string }[]; help?: string; numeric_only?: boolean
}
interface Kind { kind: string; label: string; group: string; description: string; needs_dataset: boolean; params: Param[] }
type Group = { name: string; cols: string[] }
const groupWord = (p: Param) => ({ blocks: "步驟", latents: "變項" }[p.name] ?? "構面")

export const useKinds = () => useQuery({ queryKey: ["analysis-kinds"], queryFn: () => request<Kind[]>("GET", "/analysis-kinds"), staleTime: Infinity })

interface RunnerProps { ask?: string; datasets: Dataset[]; selected?: Dataset; onSelect: (id: number) => void; onDone: (a: Analysis) => void }
const MODE = "quant-mode"

export function Runner(props: RunnerProps) {
  const [mode, setMode] = useState(() => !props.ask && localStorage.getItem(MODE) === "pro" ? "pro" : "plain")
  return (
    <div className="space-y-4">
      <div role="group" aria-label="選擇方式" className="inline-flex max-w-full flex-wrap gap-1 rounded-md bg-sunken p-1">
        {([["plain", "用問題選（白話）"], ["pro", "自己選統計方法"]] as const).map(([v, label]) => (
          <button type="button" key={v} aria-pressed={mode === v} onClick={() => { localStorage.setItem(MODE, v); setMode(v) }}
            className={cn("rounded px-3 py-1.5 text-muted hover:text-ink", mode === v && "bg-surface font-medium text-brand shadow-sm")}>{label}</button>
        ))}
      </div>
      {mode === "plain" ? <PlainRunner {...props} /> : <MethodRunner {...props} />}
    </div>
  )
}

function PlainRunner({ ask, datasets, selected, onSelect, onDone }: RunnerProps) {
  const q = useKinds()
  const [picked, setPicked] = useState<Question | undefined>(() => QUESTIONS.flatMap((g) => g.items).find((i) => i.kind === ask))
  if (!picked) return (
    <Card className="space-y-5">
      <CardTitle sub="選最接近的一個就好，選錯可以再回來換。">你想知道什麼？</CardTitle>
      {QUESTIONS.map((g) => (
        <section key={g.group}>
          <h3 className="mb-2 text-[13px] text-muted">{g.group}</h3>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {g.items.map((i) => (
              <button type="button" key={i.q} onClick={() => setPicked(i)} className="min-w-0 rounded-md border border-line px-3 py-2.5 text-left hover:border-brand hover:bg-brand-soft">
                <span className="block font-medium">{i.q}</span>
                <span className="mt-0.5 block text-[13px] text-muted">{i.eg}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </Card>
  )
  return (
    <Load q={q}>{(kinds) => {
      const kind = kinds.find((k) => k.kind === picked.kind)
      if (!kind) return <Empty title="找不到這個分析方法" />
      return (
        <Card className="min-w-0">
          <Button variant="ghost" size="sm" className="mb-2 -ml-2" onClick={() => setPicked(undefined)}><ChevronLeft />換一個問題</Button>
          <CardTitle sub={`會使用「${kind.label}」，寫論文時就用這個名稱。`}>{picked.q}</CardTitle>
          {picked.tip && <p className="mb-3 text-[13px]">{picked.tip}</p>}
          {kind.needs_dataset && !datasets.length ? <Notice>要先有資料才能分析。請到「資料集」分頁，上傳 Google 表單或 Excel 匯出的檔案。</Notice> : <>
            {kind.needs_dataset && datasets.length > 1 && (
              <Field label="用哪一份資料？" className="mb-3 max-w-md">
                <Select value={selected?.id} onChange={(e) => onSelect(Number(e.target.value))}>{datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select>
              </Field>
            )}
            <ParamForm key={`${picked.q}-${kind.needs_dataset ? selected?.id : 0}`} kind={kind} ask={picked.ask} dataset={kind.needs_dataset ? selected : undefined} onDone={onDone} />
          </>}
        </Card>
      )
    }}</Load>
  )
}

function MethodRunner({ datasets, selected, onSelect, onDone }: RunnerProps) {
  const q = useKinds()
  const [kind, setKind] = useState("descriptives")
  return (
    <Load q={q}>{(kinds) => {
      const current = kinds.find((k) => k.kind === kind) ?? kinds[0]
      if (!current) return <Empty title="後端沒有提供任何分析方法" />
      const groups = [...new Set(kinds.map((k) => k.group))]
      return (
        <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <Card className="self-start">
            <div className="lg:hidden">
              <Field label="分析方法">
                <Select value={current.kind} onChange={(e) => setKind(e.target.value)}>
                  {groups.map((g) => <optgroup key={g} label={g}>{kinds.filter((k) => k.group === g).map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}</optgroup>)}
                </Select>
              </Field>
            </div>
            <nav aria-label="分析方法" className="space-y-3 max-lg:hidden">
              {groups.map((g) => (
                <div key={g}>
                  <p className="px-2 text-xs text-muted">{g}</p>
                  {kinds.filter((k) => k.group === g).map((k) => (
                    <button type="button" key={k.kind} onClick={() => setKind(k.kind)} aria-current={k === current}
                      className={cn("block w-full rounded px-2 py-1 text-left hover:bg-brand-soft", k === current && "bg-brand-soft font-medium text-brand")}>{k.label}</button>
                  ))}
                </div>
              ))}
            </nav>
          </Card>
          <Card className="min-w-0 self-start">
            <CardTitle sub={current.description}>{current.label}</CardTitle>
            {current.needs_dataset && !datasets.length ? <Notice>這個分析需要資料集，請先到「資料集」分頁上傳。</Notice> : (
              <>
                {current.needs_dataset && (
                  <Field label="資料集" className="mb-3 max-w-md">
                    <Select value={selected?.id} onChange={(e) => onSelect(Number(e.target.value))}>{datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select>
                  </Field>
                )}
                <ParamForm key={`${current.kind}-${current.needs_dataset ? selected?.id : 0}`} kind={current} dataset={current.needs_dataset ? selected : undefined} onDone={onDone} />
              </>
            )}
          </Card>
        </div>
      )
    }}</Load>
  )
}

function ParamForm({ kind, ask, dataset, onDone }: { kind: Kind; ask?: Question["ask"]; dataset?: Dataset; onDone: (a: Analysis) => void }) {
  const params = kind.params.map((p) => ({ ...p, ...(ask?.[p.name] && { label: ask[p.name].label, help: ask[p.name].help }) }))
  const extra = ask ? params.filter((p) => !p.required && !ask[p.name]) : []
  const [values, setValues] = useState<Record<string, unknown>>(() => Object.fromEntries(kind.params.map((p) => [p.name,
    p.type === "columns" ? [] : p.type === "columns_group" ? Array.from({ length: p.name === "latents" ? 3 : 1 }, (_, i) => ({ name: `${groupWord(p)} ${i + 1}`, cols: [] })) : p.type === "boolean" ? !!p.default : String(p.default ?? "")])))
  const [title, setTitle] = useState("")
  const [error, setError] = useState("")
  const run = useSend<Record<string, unknown>, Analysis>((body) => ({ method: "POST", path: "/analyses", body }), { success: "分析完成", onSuccess: onDone })
  const set = (name: string, v: unknown) => { setValues((s) => ({ ...s, [name]: v })); setError("") }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const body: Record<string, unknown> = {}
    for (const p of params) {
      const v = values[p.name]
      if (p.type === "columns_group") {
        const used = (v as Group[]).filter((g) => g.cols.length)
        const names = used.map((g) => g.name.trim())
        if (names.some((n) => !n) || new Set(names).size !== names.length) return setError(`「${p.label}」每一組都要有不重複的名稱。`)
        if (used.length) body[p.name] = Object.fromEntries(used.map((g) => [g.name.trim(), g.cols]))
        else if (p.required) return setError(`請在「${p.label}」至少一組指派欄位。`)
      } else if (p.type === "columns") {
        if ((v as string[]).length) body[p.name] = v
        else if (p.required) return setError(`請勾選「${p.label}」。`)
      } else if (p.type === "number") {
        if (v !== "") body[p.name] = Number(v)
      } else if (v !== "") body[p.name] = v
    }
    run.mutate({ dataset_id: dataset?.id ?? null, kind: kind.kind, title, params: body })
  }

  const field = (p: Param) => <ParamField key={p.name} p={p} value={values[p.name]} set={(v) => set(p.name, v)}
    columns={(dataset?.columns ?? []).filter((c) => !p.numeric_only || c.dtype === "numeric")} />
  const titleField = <Field label="結果標題（可留空）"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={kind.label} /></Field>

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {params.filter((p) => !extra.includes(p)).map(field)}
        {!ask && titleField}
      </div>
      {ask && (
        <details>
          <summary className="cursor-pointer text-[13px] text-muted hover:text-ink">更多設定（可以不管）</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">{extra.map(field)}{titleField}</div>
        </details>
      )}
      {error && <Notice tone="bad">{error}</Notice>}
      {run.error && <Notice tone="bad">{run.error.message}</Notice>}
      <Button type="submit" loading={run.isPending}><Play />{ask ? "看結果" : "執行分析"}</Button>
    </form>
  )
}

function ParamField({ p, value, set, columns }: { p: Param; value: unknown; set: (v: unknown) => void; columns: Column[] }) {
  const label = p.required ? p.label : `${p.label}（選填）`
  if (p.type === "boolean") return (
    <div className="self-end pb-2"><Checkbox checked={!!value} onCheckedChange={set} label={p.label} />{p.help && <p className="text-xs text-muted">{p.help}</p>}</div>
  )
  if (p.type === "columns" || p.type === "columns_group") return (
    <div className="min-w-0 space-y-1 sm:col-span-2">
      <p className="text-[13px] font-medium">{label}</p>
      {p.type === "columns" ? <ColumnPicker columns={columns} value={value as string[]} onChange={set} />
        : <Groups word={groupWord(p)} columns={columns} value={value as Group[]} onChange={set} />}
      {p.help && <p className="text-xs text-muted">{p.help}</p>}
    </div>
  )
  return (
    <Field label={label} hint={p.help}>
      {p.type === "column" || p.type === "select" ? (
        <Select value={value as string} required={p.required} onChange={(e) => set(e.target.value)}>
          {(p.type === "column" || !p.options?.some((o) => o.value === value)) && <option value="">{p.required ? "請選擇" : "不指定"}</option>}
          {p.type === "column" ? columns.map((c) => <option key={c.name} value={c.name}>{c.name}{c.label && `（${c.label}）`}</option>)
            : p.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </Select>
      ) : <Input type={p.type === "number" ? "number" : "text"} step="any" required={p.required} value={value as string} onChange={(e) => set(e.target.value)} />}
    </Field>
  )
}

function Groups({ word, columns, value, onChange }: { word: string; columns: Column[]; value: Group[]; onChange: (v: Group[]) => void }) {
  const patch = (i: number, g: Partial<Group>) => onChange(value.map((x, j) => (j === i ? { ...x, ...g } : x)))
  return (
    <div className="space-y-2">
      <div className="grid gap-2 md:grid-cols-2">
        {value.map((g, i) => (
          <div key={i} className="min-w-0 space-y-1.5 rounded-md bg-sunken p-2">
            <div className="flex gap-1">
              <Input aria-label={`第 ${i + 1} 組名稱`} value={g.name} onChange={(e) => patch(i, { name: e.target.value })} className="h-8" />
              <Button variant="ghost" size="icon" aria-label={`移除${g.name}`} disabled={value.length === 1} onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 /></Button>
            </div>
            <ColumnPicker columns={columns} value={g.cols} onChange={(cols) => patch(i, { cols })} />
          </div>
        ))}
      </div>
      <Button variant="outline" size="sm" onClick={() => onChange([...value, { name: `${word} ${value.length + 1}`, cols: [] }])}><Plus />新增一組</Button>
    </div>
  )
}
