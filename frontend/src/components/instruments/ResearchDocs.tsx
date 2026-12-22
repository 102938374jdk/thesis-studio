import { Download } from "lucide-react"
import { useState } from "react"
import { Load } from "@/components/shared"
import { Button, Card, CardTitle, Field, Input, Notice } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"

interface Docs { fields: { key: string; label: string; value: string }[]; docs: { kind: string; title: string; use: string }[] }

export function ResearchDocs() {
  const q = useGet<Docs>("/research-docs")
  return <Load q={q}>{(d) => <Body d={d} />}</Load>
}

function Body({ d }: { d: Docs }) {
  const { base } = useProject()
  const [v, setV] = useState(() => Object.fromEntries(d.fields.map((f) => [f.key, f.value])))
  const save = useSend<void>(() => ({ method: "PUT", path: "/research-docs/info", body: v }), { success: "已儲存，下載的文件會自動帶入" })
  const dirty = d.fields.some((f) => f.value !== v[f.key])
  return (
    <div className="space-y-4">
      <Card>
        <CardTitle sub="填一次，下面的文件都會帶入。沒填的會留底線讓你手寫。">基本資料</CardTitle>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {d.fields.map((f) => <Field key={f.key} label={f.label}><Input value={v[f.key]} maxLength={500} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} /></Field>)}
          </div>
          <Button type="submit" disabled={!dirty} loading={save.isPending}>儲存</Button>
        </form>
      </Card>
      <Notice tone="neutral">這些是通用範本。學校有規定格式，或研究需要送倫理審查（IRB）時，以學校的版本為準。</Notice>
      <Card>
        <CardTitle sub={dirty ? "基本資料還沒儲存，現在下載會用舊的內容。" : "都是 Word 檔，下載後可以再改。"}>可下載的文件</CardTitle>
        <ul>{d.docs.map((x) => (
          <li key={x.kind} className="flex flex-wrap items-center gap-2 border-t border-line py-2.5 first:border-0">
            <div className="min-w-48 flex-1"><p className="font-medium">{x.title}</p><p className="text-[13px] text-muted">{x.use}</p></div>
            <Button asChild size="sm" variant="outline"><a href={`/api${base}/research-docs/${x.kind}`} aria-label={`下載${x.title}`}><Download />下載</a></Button>
          </li>
        ))}</ul>
      </Card>
    </div>
  )
}
