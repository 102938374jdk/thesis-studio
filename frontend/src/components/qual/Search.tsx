import { useState } from "react"
import { Load } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Field, Input, Notice, Select } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"
import { flatten, indent, type Code } from "./util"

interface Hit { transcript_id: number; start: number; end: number; quote: string; ref: string; codes: string[] }
const key = (h: Hit) => `${h.transcript_id}-${h.start}`

export function Search({ codes }: { codes: Code[] }) {
  const [text, setText] = useState("")
  const [q, setQ] = useState("")
  const [on, setOn] = useState<Set<string>>(new Set())
  const [code, setCode] = useState("")
  const hits = useGet<Hit[]>(q ? `/qual/search?q=${encodeURIComponent(q)}` : null)
  const bulk = useSend<Hit[], { created: number }>((items) => ({ method: "POST", path: "/codings/bulk", body: { code_id: Number(code), items: items.map(({ transcript_id, start, end }) => ({ transcript_id, start, end })) } }),
    { success: (d) => `已標上 ${d.created} 句`, onSuccess: () => setOn(new Set()) })
  return (
    <Card>
      <CardTitle sub="在所有資料裡找同一個詞，勾選後一次標上編碼。多個詞用空白隔開，出現任何一個就會列出。">找文字</CardTitle>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); setOn(new Set()) }}>
        <Field label="要找的詞" className="min-w-0 flex-1 basis-52"><Input value={text} onChange={(e) => setText(e.target.value)} placeholder="例：家長 壓力" /></Field>
        <Button type="submit" disabled={!text.trim()}>找</Button>
      </form>
      {q && <div className="mt-4"><Load q={hits}>{(list) => !list.length ? <Notice tone="neutral">沒有找到「{q}」。</Notice> : (
        <>
          <div className="mb-2 flex flex-wrap items-center gap-3">
            <Checkbox checked={on.size === list.length} onCheckedChange={(c) => setOn(new Set(c ? list.map(key) : []))} label={`全選（${list.length} 句）`} />
            <Select aria-label="要標的編碼" className="w-48" value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">選擇編碼</option>
              {flatten(codes).map(({ code: c, depth }) => <option key={c.id} value={c.id}>{indent(depth)}{c.name}</option>)}
            </Select>
            <Button size="sm" disabled={!code || !on.size} loading={bulk.isPending} onClick={() => bulk.mutate(list.filter((h) => on.has(key(h))))}>標上編碼（{on.size}）</Button>
          </div>
          <ul>{list.map((h) => (
            <li key={key(h)} className="border-t border-line py-2">
              <Checkbox checked={on.has(key(h))} label={h.quote} onCheckedChange={(c) => setOn((s) => { const n = new Set(s); if (c) n.add(key(h)); else n.delete(key(h)); return n })} />
              <p className="mt-1 flex flex-wrap gap-1.5 pl-6 text-[13px] text-muted">{h.ref}{h.codes.map((c) => <Badge key={c} tone="brand">{c}</Badge>)}</p>
            </li>
          ))}</ul>
        </>
      )}</Load></div>}
    </Card>
  )
}
