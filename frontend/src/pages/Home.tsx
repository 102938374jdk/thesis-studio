import { LogoutButton } from "@/components/Auth"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Archive, Copy, Download, FlaskConical, Pencil, Plus, Upload } from "lucide-react"
import { useRef, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { toast } from "sonner"
import { Load } from "@/components/shared"
import { Button, Confirm, Dialog, Empty, Field, Input, Select, Textarea } from "@/components/ui"
import { request } from "@/lib/api"
import type { Project } from "@/lib/types"
import { nf } from "@/lib/utils"
import { WEB } from "@/web/client"
import { AccountButton, purgeCloud } from "@/web/WebRoot"

type Editing = { mode: "new" | "copy" | "rename"; project?: Project } | null

export default function Home() {
  const q = useQuery({ queryKey: ["projects"], queryFn: () => request<Project[]>("GET", "/projects") })
  const qc = useQueryClient()
  const go = useNavigate()
  const [edit, setEdit] = useState<Editing>(null)
  const [trash, setTrash] = useState<Project | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ["projects"] })
  const run = useMutation({
    mutationFn: (f: () => Promise<Project | { moved_to: string }>) => f(),
    onSuccess: (r) => { refresh(); setEdit(null); if ("moved_to" in r) { toast.success("已封存"); qc.invalidateQueries({ queryKey: ["archived"] }) } },
  })
  const open = (f: () => Promise<Project>, to: string) => run.mutate(async () => { const p = await f(); await refresh(); go(`/p/${p.slug}/${to}`); return p })
  const demo = () => open(() => request<Project>("POST", "/projects/demo"), "health")

  return (
    <div className="mx-auto min-h-dvh max-w-6xl px-4 py-8 md:px-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-semibold">論文專案</h1><p className="text-muted">{WEB ? "登入後會加密同步，換裝置也能接著寫。" : "每個專案的文獻、資料與草稿各自存在這台電腦的 workspaces 資料夾。"}</p></div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => file.current?.click()}><Upload />匯入 zip</Button>
          <Button variant="outline" onClick={demo} loading={run.isPending && !edit}><FlaskConical />建立範例專案</Button>
          <Button onClick={() => setEdit({ mode: "new" })}><Plus />新增專案</Button>
          <LogoutButton />
          <AccountButton />
          <input ref={file} type="file" accept=".zip" hidden onChange={(e) => {
            const f = e.target.files?.[0]; e.target.value = ""
            if (!f) return
            const d = new FormData(); d.append("file", f); d.append("name", f.name.replace(/\.zip$/i, ""))
            run.mutate(() => request<Project>("POST", "/projects/import", d))
          }} />
        </div>
      </header>
      <Load q={q}>{(ps) => ps.length === 0
        ? <Empty title="還沒有專案" action={<Button onClick={() => setEdit({ mode: "new" })}><Plus />新增專案</Button>}>新增後會自動建立第一章到第五章的空白骨架。想先看完整流程，可以建立範例專案。</Empty>
        : <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
          {ps.map((p) => (
            <li key={p.slug} className="flex flex-wrap items-center gap-x-6 gap-y-2 p-4">
              <Link to={`/p/${p.slug}/health`} className="min-w-60 flex-1 hover:underline">
                <span className="block text-base font-medium">{p.name}</span>
                {p.description && <span className="block text-[13px] text-muted">{p.description}</span>}
              </Link>
              <p className="text-[13px] text-muted tabular-nums">{nf(p.characters)} 字　文獻 {p.counts.sources}　資料集 {p.counts.datasets}　逐字稿 {p.counts.transcripts}<br />更新 {p.updated_at.replace("T", " ").slice(0, 16)}</p>
              <div className="flex gap-1">
                <Button variant="ghost" size="icon" aria-label={`重新命名 ${p.name}`} title="重新命名" onClick={() => setEdit({ mode: "rename", project: p })}><Pencil /></Button>
                <Button variant="ghost" size="icon" aria-label={`複製 ${p.name}`} title="複製" onClick={() => setEdit({ mode: "copy", project: p })}><Copy /></Button>
                <Button variant="ghost" size="icon" asChild><a href={`/api/projects/${p.slug}/archive.zip`} aria-label={`匯出 ${p.name}`} title="匯出 zip"><Download /></a></Button>
                <Button variant="ghost" size="icon" aria-label={`封存 ${p.name}`} title="封存" onClick={() => setTrash(p)}><Archive /></Button>
              </div>
            </li>
          ))}
        </ul>}
      </Load>
      <Archived />
      {edit && <EditDialog edit={edit} onClose={() => setEdit(null)} pending={run.isPending} onSubmit={(name, description, outline) => {
        const p = edit.project
        if (edit.mode === "new") open(() => request<Project>("POST", "/projects", { name, description, outline }), "library")
        else if (edit.mode === "copy") run.mutate(() => request<Project>("POST", `/projects/${p!.slug}/copy`, { name }))
        else run.mutate(() => request<Project>("PATCH", `/projects/${p!.slug}`, { name, description }))
      }} />}
      <Confirm open={!!trash} onOpenChange={() => setTrash(null)} title="封存專案" confirmLabel="封存" onConfirm={() => { const s = trash!.slug; run.mutate(() => request("DELETE", `/projects/${s}`)) }}>
        「{trash?.name}」會移到下方的「已封存」，不會永久刪除，隨時可以復原。
      </Confirm>
    </div>
  )
}

function Archived() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ["archived"], queryFn: () => request<{ id: string; name: string }[]>("GET", "/archived") })
  const [del, setDel] = useState<{ id: string; name: string } | null>(null)
  const act = useMutation({
    mutationFn: (f: () => Promise<string>) => f(),
    onSuccess: (m) => { toast.success(m); qc.invalidateQueries({ queryKey: ["archived"] }); qc.invalidateQueries({ queryKey: ["projects"] }) },
  })
  if (!q.data?.length) return null
  return (
    <details className="mt-6">
      <summary className="cursor-pointer text-muted hover:text-ink">已封存（{q.data.length}）</summary>
      <ul className="mt-2 divide-y divide-line rounded-lg border border-line bg-surface">
        {q.data.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
            <span className="min-w-40 flex-1 wrap-anywhere">{p.name}</span>
            <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate(async () => { await request("POST", `/archived/${p.id}/restore`); return "已復原" })}>復原</Button>
            <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => setDel(p)}>永久刪除</Button>
          </li>
        ))}
      </ul>
      <Confirm open={!!del} onOpenChange={() => setDel(null)} title="永久刪除專案" confirmLabel="永久刪除"
        onConfirm={() => { const id = del!.id; act.mutate(async () => { await purgeCloud(id); await request("DELETE", `/archived/${id}`); return "已永久刪除" }) }}>
        「{del?.name}」的文獻、資料、草稿與版本紀錄都會刪掉{WEB && "，包括雲端那份"}，無法復原。
      </Confirm>
    </details>
  )
}

function EditDialog({ edit, onClose, onSubmit, pending }: { edit: NonNullable<Editing>; onClose: () => void; onSubmit: (n: string, d: string, outline: string) => void; pending: boolean }) {
  const p = edit.project
  const [name, setName] = useState(edit.mode === "copy" ? `${p!.name}（副本）` : p?.name ?? "")
  const [desc, setDesc] = useState(p?.description ?? "")
  const [outline, setOutline] = useState("mixed")
  const title = { new: "新增專案", copy: "複製專案", rename: "重新命名" }[edit.mode]
  return (
    <Dialog open onOpenChange={onClose} title={title}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (name.trim()) onSubmit(name.trim(), desc.trim(), outline) }}>
        <Field label="論文題目或專案名稱"><Input value={name} onChange={(e) => setName(e.target.value)} autoFocus required maxLength={200} /></Field>
        {edit.mode === "new" && <Field label="你的研究怎麼做？" hint="會照這個類型排好五章的小節，之後都可以改。">
          <Select value={outline} onChange={(e) => setOutline(e.target.value)}>
            <option value="mixed">還不確定，或問卷加訪談</option>
            <option value="survey">發問卷，看現況和關係</option>
            <option value="experiment">教學實驗，比較有沒有效</option>
            <option value="qualitative">訪談或觀察</option>
          </Select>
        </Field>}
        {edit.mode !== "copy" && <Field label="說明（可留空）"><Textarea value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>}
        <div className="flex justify-end"><Button type="submit" loading={pending}>{title}</Button></div>
      </form>
    </Dialog>
  )
}
