import { diffChars } from "diff"
import { LoaderCircle } from "lucide-react"
import { Fragment, useMemo, type ReactNode } from "react"
import type { UseQueryResult } from "@tanstack/react-query"
import type { ResultTable } from "@/lib/types"
import { cn } from "@/lib/utils"
import { Notice } from "./ui"

export function Page({ title, sub, actions, children }: { title: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-7xl px-4 py-5 md:px-7">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0"><h1 className="text-xl font-semibold">{title}</h1>{sub && <p className="max-w-3xl text-[13px] text-muted">{sub}</p>}</div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

/** 查詢的載入／錯誤／完成三態 */
export function Load<T>({ q, children }: { q: UseQueryResult<T>; children: (data: T) => ReactNode }) {
  if (q.error) return <Notice tone="bad">{q.error.message}</Notice>
  if (q.data === undefined) return <p className="flex items-center gap-2 py-8 text-muted"><LoaderCircle className="size-4 animate-spin" />載入中</p>
  return <>{children(q.data)}</>
}

/** 顯示輕量標記：**粗** *斜* */
export function Rich({ text }: { text: string }) {
  const lit = (s: string) => s.replaceAll("\uE000", "*") // \* 是字面星號（顯著標記）
  return <>{text.replaceAll("\\*", "\uE000").split(/(\*\*.+?\*\*|\*[^*\n]+?\*)/).map((p, i) =>
    p.startsWith("**") && p.length > 4 ? <strong key={i}>{lit(p.slice(2, -2))}</strong>
      : p.startsWith("*") && p.endsWith("*") && p.length > 2 ? <em key={i}>{lit(p.slice(1, -1))}</em> : <Fragment key={i}>{lit(p)}</Fragment>)}</>
}

/** APA 三線表 */
export function ApaTable({ table }: { table: ResultTable }) {
  return (
    <figure className="font-manuscript text-[15px]">
      <figcaption className="mb-1">{table.title}</figcaption>
      <div className="overflow-x-auto">
        <table className="w-full border-y-2 border-ink">
          <thead className="border-b border-ink">
            <tr>{table.columns.map((c) => <th key={c.key} className={cn("px-2.5 py-1 font-normal whitespace-nowrap", c.align === "left" ? "text-left" : "text-center", c.italic && "italic")}>{c.label}</th>)}</tr>
          </thead>
          <tbody>{table.rows.map((r, i) => (
            <tr key={i}>{table.columns.map((c) => <td key={c.key} className={cn("px-2.5 py-0.5 tabular-nums", String(r[c.key] ?? "").length > 24 && "min-w-52", /^[\d\s.,<>[\]*\\−-]+$/.test(String(r[c.key] ?? "")) && "whitespace-nowrap", c.align === "left" ? "text-left" : "text-center")}><Rich text={String(r[c.key] ?? "")} /></td>)}</tr>
          ))}</tbody>
        </table>
      </div>
      {table.note && <p className="mt-1 text-[13px]"><em>註</em>：<Rich text={table.note} /></p>}
    </figure>
  )
}

/** 逐字 Diff（中文不分詞，用字元級）。過長時改逐行避免卡住 */
export function DiffView({ before, after, className }: { before: string; after: string; className?: string }) {
  const parts = useMemo(() => {
    const long = before.length + after.length > 12000
    if (!long) return diffChars(before, after)
    const a = before.split("\n"), b = new Set(after.split("\n")), old = new Set(a)
    return [...a.filter((l) => !b.has(l)).map((v) => ({ value: v + "\n", removed: true, added: false })),
      ...after.split("\n").map((v) => ({ value: v + "\n", added: !old.has(v), removed: false }))]
  }, [before, after])
  return (
    <div className={cn("rounded-md border border-line bg-surface p-3 font-manuscript text-base leading-loose whitespace-pre-wrap", className)}>
      {parts.map((p, i) => p.added ? <ins key={i} className="bg-ok-soft text-ok decoration-1 underline-offset-4">{p.value}</ins>
        : p.removed ? <del key={i} className="bg-mark-soft text-mark">{p.value}</del> : <span key={i}>{p.value}</span>)}
    </div>
  )
}
