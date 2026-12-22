import { Pencil, Trash2 } from "lucide-react"
import { useState } from "react"
import { Badge, Button, Card, CardTitle, Confirm, Dialog, Field, Input, Select, Textarea } from "@/components/ui"
import { useSend } from "@/lib/api"
import { descendants, flatten, indent, LEVELS, PALETTE, ROLES, type Code } from "./util"

type Draft = Omit<Code, "id" | "count"> & { id?: number }

export function CodeTree({ codes }: { codes: Code[] }) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [into, setInto] = useState("")
  const [del, setDel] = useState<Code | null>(null)
  const [merging, setMerging] = useState(false)
  const close = () => { setDraft(null); setInto("") }

  const save = useSend<Draft>(({ id, ...body }) => ({ method: id ? "PATCH" : "POST", path: id ? `/codes/${id}` : "/codes", body }), { success: "編碼已儲存", onSuccess: close })
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/codes/${id}` }), { success: "已刪除編碼" })
  const merge = useSend<{ id: number; into: number }>((v) => ({ method: "POST", path: `/codes/${v.id}/merge`, body: { into_id: v.into } }), { success: "已合併", onSuccess: close })

  const banned = draft?.id ? new Set(descendants(codes, draft.id)) : new Set<number>()
  const target = codes.find((c) => c.id === Number(into))

  return (
    <Card>
      <CardTitle actions={<Button size="sm" onClick={() => setDraft({ name: "", parent_id: null, level: "open", description: "", include: "", exclude: "", role: "", color: PALETTE[codes.length % PALETTE.length] })}>新增編碼</Button>}>編碼樹</CardTitle>
      {codes.length === 0 ? <p className="text-muted">還沒有編碼。新增一個，或在右側反白文字後建立。</p> : (
        <ul className="max-h-[70dvh] overflow-y-auto">
          {flatten(codes).map(({ code, depth }) => (
            <li key={code.id} className="flex items-center gap-1.5 border-t border-line py-1 first:border-0" style={{ paddingLeft: Math.min(depth, 5) * 14 }}>
              <span className="size-3 shrink-0 rounded-sm" style={{ background: code.color }} />
              <span className="min-w-0 flex-1 break-words">{code.name}</span>
              <Badge>{LEVELS[code.level] ?? code.level}</Badge>
              <span className="w-6 text-right tabular-nums text-muted" title="編碼次數">{code.count}</span>
              <Button variant="ghost" size="icon" aria-label={`編輯 ${code.name}`} onClick={() => setDraft(code)}><Pencil /></Button>
              <Button variant="ghost" size="icon" aria-label={`刪除 ${code.name}`} onClick={() => setDel(code)}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={!!draft} onOpenChange={(o) => !o && close()} title={draft?.id ? "編輯編碼" : "新增編碼"}>
        {draft && (
          <form className="space-y-3" onSubmit={(e) => {
            e.preventDefault()
            const { id, name, parent_id, level, description, color, include, exclude, role } = draft
            save.mutate({ id, name, parent_id, level, description, color, include, exclude, role })
          }}>
            <Field label="名稱"><Input required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="層級"><Select value={draft.level} onChange={(e) => setDraft({ ...draft, level: e.target.value })}>
                {Object.entries(LEVELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </Select></Field>
              <Field label="上一層（歸到哪一類）"><Select value={draft.parent_id ?? ""} onChange={(e) => setDraft({ ...draft, parent_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">（最上層）</option>
                {flatten(codes).filter((x) => !banned.has(x.code.id)).map(({ code, depth }) => <option key={code.id} value={code.id}>{indent(depth)}{code.name}</option>)}
              </Select></Field>
            </div>
            <Field label="定義" hint="這個編碼在說什麼，一兩句話"><Textarea className="min-h-16" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></Field>
            <details>
              <summary className="cursor-pointer text-[13px] text-muted hover:text-ink">編碼規則與主軸角色（選填）</summary>
              <div className="mt-3 space-y-3">
                <Field label="什麼情況要標"><Textarea className="min-h-16" value={draft.include} onChange={(e) => setDraft({ ...draft, include: e.target.value })} /></Field>
                <Field label="什麼情況不標"><Textarea className="min-h-16" value={draft.exclude} onChange={(e) => setDraft({ ...draft, exclude: e.target.value })} /></Field>
                <Field label="主軸編碼角色" hint="用紮根理論才需要"><Select value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value })}>
                  <option value="">不指定</option>
                  {Object.entries(ROLES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </Select></Field>
              </div>
            </details>
            <Field label="顏色"><Input type="color" className="w-20 p-1" value={draft.color} onChange={(e) => setDraft({ ...draft, color: e.target.value })} /></Field>
            <div className="flex justify-end"><Button type="submit" loading={save.isPending}>儲存</Button></div>
            {draft.id && codes.length > 1 && (
              <div className="flex items-end gap-2 border-t border-line pt-3">
                <Field label="合併到另一個編碼" className="min-w-0 flex-1"><Select value={into} onChange={(e) => setInto(e.target.value)}>
                  <option value="">請選擇</option>
                  {codes.filter((c) => c.id !== draft.id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </Select></Field>
                <Button variant="danger" disabled={!target} onClick={() => setMerging(true)}>合併</Button>
              </div>
            )}
          </form>
        )}
      </Dialog>
      <Confirm open={merging} onOpenChange={setMerging} title="合併編碼" confirmLabel="合併" onConfirm={() => draft?.id && target && merge.mutate({ id: draft.id, into: target.id })}>
        「{draft?.name}」的編碼段落與子編碼會移到「{target?.name}」，原編碼會刪除。
      </Confirm>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除編碼" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        刪除「{del?.name}」及其 {del?.count} 筆編碼段落。子編碼會上移一層。
      </Confirm>
    </Card>
  )
}
