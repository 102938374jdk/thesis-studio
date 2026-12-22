import { useEffect, useRef, useState } from "react"
import { Badge, Button, Card, CardTitle, Confirm, Input, Select, Textarea } from "@/components/ui"
import { useSend } from "@/lib/api"
import { flatten, indent, PALETTE, toCodePoint, type Code, type Coding, type Transcript } from "./util"

interface Suggestion { name: string; start: number; end: number; quote: string; reason: string }
type Sel = { start: number; end: number; quote: string }

/** second：第二位編碼者。看不到第一位的標記，資料另外存 */
export function Coder({ t, codes, second = false }: { t: Transcript; codes: Code[]; second?: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const [sel, setSel] = useState<Sel | null>(null)
  const [codeId, setCodeId] = useState("")
  const [newName, setNewName] = useState("")
  const [memo, setMemo] = useState("")
  const [active, setActive] = useState<number[]>([])
  const [del, setDel] = useState<Coding | null>(null)
  const [suggestions, setSuggestions] = useState<{ provider: string; items: Suggestion[] } | null>(null)

  useEffect(() => {
    const read = () => {
      const s = window.getSelection(), el = box.current
      // 選取收合時保留目前工具列，避免點到下拉選單就消失
      if (!s || !el || s.isCollapsed || !s.rangeCount) return
      const r = s.getRangeAt(0)
      if (!el.contains(r.startContainer) || !el.contains(r.endContainer)) return
      const before = document.createRange()
      before.selectNodeContents(el)
      before.setEnd(r.startContainer, r.startOffset)
      const from = before.toString().length, quote = r.toString()
      if (!quote.trim()) return
      setSel({ start: toCodePoint(t.text, from), end: toCodePoint(t.text, from + quote.length), quote })
    }
    document.addEventListener("selectionchange", read)
    return () => document.removeEventListener("selectionchange", read)
  }, [t.text])

  const done = () => { setSel(null); setNewName(""); setMemo(""); window.getSelection()?.removeAllRanges() }
  const createCode = useSend<string, Code>((name) => ({ method: "POST", path: "/codes", body: { name, color: PALETTE[codes.length % PALETTE.length] } }))
  const addCoding = useSend<Sel & { code_id: number; memo: string }>((v) => ({ method: "POST", path: second ? "/second-codings" : "/codings", body: { transcript_id: t.id, code_id: v.code_id, start: v.start, end: v.end, memo: v.memo } }), { success: "已編碼" })
  const patch = useSend<{ id: number; memo?: string; code_id?: number }>(({ id, ...body }) => ({ method: "PATCH", path: `/codings/${id}`, body }), { success: "已更新" })
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/${second ? "second-codings" : "codings"}/${id}` }), { success: "已刪除" })
  const suggest = useSend<void, { provider: string; suggestions: Suggestion[] }>(() => ({ method: "POST", path: `/transcripts/${t.id}/suggest-codes` }),
    { onSuccess: (d) => setSuggestions({ provider: d.provider, items: d.suggestions }) })

  /** 既有同名編碼就沿用，否則新建 */
  const idFor = async (name: string) => codes.find((c) => c.name === name)?.id ?? (await createCode.mutateAsync(name)).id
  const busy = createCode.isPending || addCoding.isPending

  async function apply() {
    if (!sel) return
    try {
      const code_id = codeId === "new" ? await idFor(newName.trim()) : Number(codeId)
      await addCoding.mutateAsync({ ...sel, code_id, memo })
      setCodeId(String(code_id))
      done()
    } catch { /* 錯誤訊息由全域提示顯示 */ }
  }
  async function accept(s: Suggestion) {
    try {
      await addCoding.mutateAsync({ start: s.start, end: s.end, quote: s.quote, code_id: await idFor(s.name), memo: "" })
      setSuggestions((v) => v && { ...v, items: v.items.filter((x) => x !== s) })
    } catch { /* 同上 */ }
  }

  // 依所有編碼邊界切成不重疊片段
  const chars = Array.from(t.text)
  const cuts = [...new Set([0, chars.length, ...t.codings.flatMap((c) => [c.start, c.end])])].filter((n) => n >= 0 && n <= chars.length).sort((a, b) => a - b)
  const segments = cuts.slice(0, -1).map((a, i) => ({ a, text: chars.slice(a, cuts[i + 1]).join(""), on: t.codings.filter((c) => c.start <= a && c.end >= cuts[i + 1]) }))
  const shown = t.codings.filter((c) => active.includes(c.id))

  return (
    <div className="min-w-0 space-y-4">
      <Card>
        <CardTitle sub="反白文字即可編碼；點有底色的段落看備註" actions={!second && <Button size="sm" variant="outline" loading={suggest.isPending} onClick={() => suggest.mutate()}>建議編碼</Button>}>
          {t.title}{t.participant && `（${t.participant}）`}
        </CardTitle>
        <div ref={box} className="text-[15px] leading-[2.4] break-words whitespace-pre-wrap">
          {segments.map((s) => !s.on.length ? <span key={s.a}>{s.text}</span> : (
            <span key={s.a} role="button" tabIndex={0} title={s.on.map((c) => c.code_name).join("、")}
              className="box-decoration-clone cursor-pointer py-0.5"
              style={{
                backgroundColor: `color-mix(in srgb, ${s.on[0].color} 20%, transparent)`,
                // 重疊編碼：每多一個多一條底線
                boxShadow: s.on.map((c, i) => `inset 0 -${2 + i * 3}px 0 ${c.color}`).join(","),
              }}
              onClick={() => { if (window.getSelection()?.isCollapsed) setActive(s.on.map((c) => c.id)) }}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setActive(s.on.map((c) => c.id)))}>
              {s.text}
            </span>
          ))}
        </div>
        {sel && (
          <div role="toolbar" aria-label="為選取文字編碼" className="sticky bottom-2 z-10 mt-3 space-y-2 rounded-md border border-brand bg-surface p-3 shadow-lg">
            <p className="line-clamp-2 text-[13px] text-muted">「{sel.quote}」</p>
            <div className="flex flex-wrap gap-2">
              <Select aria-label="編碼" className="w-48" value={codeId} onChange={(e) => setCodeId(e.target.value)}>
                <option value="">選擇編碼</option>
                <option value="new">新建編碼</option>
                {flatten(codes).map(({ code, depth }) => <option key={code.id} value={code.id}>{indent(depth)}{code.name}</option>)}
              </Select>
              {codeId === "new" && <Input aria-label="新編碼名稱" className="w-48" placeholder="新編碼名稱" value={newName} onChange={(e) => setNewName(e.target.value)} />}
              {!second && <Input aria-label="備註" className="w-48" placeholder="備註（可空）" value={memo} onChange={(e) => setMemo(e.target.value)} />}
              <Button disabled={!codeId || (codeId === "new" && !newName.trim())} loading={busy} onClick={apply}>套用</Button>
              <Button variant="outline" onClick={done}>取消</Button>
            </div>
          </div>
        )}
      </Card>

      {suggestions && (
        <Card>
          <CardTitle sub={`來源：${suggestions.provider}。請逐項判斷`} actions={<Button size="sm" variant="ghost" onClick={() => setSuggestions(null)}>關閉</Button>}>建議編碼</CardTitle>
          {suggestions.items.length === 0 && <p className="text-muted">沒有待處理的建議。</p>}
          {suggestions.items.map((s, i) => (
            <div key={i} className="flex flex-wrap items-start gap-2 border-t border-line py-2">
              <div className="min-w-48 flex-1"><Badge tone="brand">{s.name}</Badge><p className="mt-1">「{s.quote}」</p><p className="text-[13px] text-muted">{s.reason}</p></div>
              <Button size="sm" disabled={busy} onClick={() => accept(s)}>採納</Button>
              <Button size="sm" variant="outline" onClick={() => setSuggestions({ ...suggestions, items: suggestions.items.filter((x) => x !== s) })}>略過</Button>
            </div>
          ))}
        </Card>
      )}

      {t.codings.length > 0 && (
        <Card>
          <CardTitle actions={shown.length > 0 && <Button size="sm" variant="ghost" onClick={() => setActive([])}>顯示全部</Button>}>
            {shown.length ? "所選段落的編碼" : `本稿編碼（${t.codings.length}）`}
          </CardTitle>
          <div className="max-h-96 overflow-y-auto">
            {(shown.length ? shown : t.codings).map((c) => (
              <div key={c.id} className="space-y-1.5 border-t border-line py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="size-3 rounded-sm" style={{ background: c.color }} />
                  {second ? <span>{c.code_name}</span> : <Select aria-label="變更編碼" className="h-7.5 w-44" value={c.code_id} onChange={(e) => patch.mutate({ id: c.id, code_id: Number(e.target.value) })}>
                    {codes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  </Select>}
                  <Button size="sm" variant="danger" className="ml-auto" onClick={() => setDel(c)}>刪除</Button>
                </div>
                <p>「{c.quote}」</p>
                {!second && <Textarea key={c.memo} aria-label="備註" className="min-h-9" placeholder="備註" defaultValue={c.memo}
                  onBlur={(e) => e.target.value !== c.memo && patch.mutate({ id: c.id, memo: e.target.value })} />}
              </div>
            ))}
          </div>
        </Card>
      )}
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除這筆編碼" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        只移除「{del?.code_name}」的標記與備註，逐字稿原文不變。
      </Confirm>
    </div>
  )
}
