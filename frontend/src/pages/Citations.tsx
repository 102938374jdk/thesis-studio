import { Download, Link2 } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router-dom"
import { Load, Page, Rich } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Checkbox, Empty, Field, Input, Notice, Select, type Tone } from "@/components/ui"
import { download } from "@/web/client"
import { useGet, useProject, useSend } from "@/lib/api"

interface Place { section_id: number; block_id: number; label: string; text: string }
interface Report {
  ok: boolean; references: { id: number; text: string; count: number; missing_fields: string[]; verified: boolean }[]
  unknown_tokens: Place[]; unmatched_manual: Place[]; manual_matched: Place[]; uncited_claims: Place[]; placeholders: Place[]; never_cited: { id: number; text: string }[]
}

export default function Citations() {
  const { slug } = useProject()
  const q = useGet<Report>("/citations/report")
  const link = useSend<void, { converted: number }>(() => ({ method: "POST", path: "/citations/link-manual" }), { success: (r) => `已連結 ${r.converted} 處；敘述式與含多筆的引用請手動處理` })
  const Issues = ({ title, tone, items, help }: { title: string; tone: Tone; items: Place[]; help: string }) => items.length === 0 ? null : (
    <details open={tone === "bad"} className="border-t border-line py-2.5">
      <summary className="font-medium"><Badge tone={tone} className="mr-2 tabular-nums">{items.length}</Badge>{title}</summary>
      <p className="mt-1 text-[13px] text-muted">{help}</p>
      <ul className="mt-2 space-y-1.5">{items.map((p, i) => <li key={i} className="flex gap-3"><Link className="w-40 shrink-0 truncate text-brand underline" to={`/p/${slug}/writing?section=${p.section_id}&block=${p.block_id}`}>{p.label}</Link><span className="min-w-0 break-words">{p.text}</span></li>)}</ul>
    </details>)
  return (
    <Page title="引用檢查與匯出" sub="參考文獻由內文引用自動產生，因此不會漏列或多列；這裡列出對不起來的地方。">
      <Load q={q}>{(r) => (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="space-y-5">
            <Card>
              <CardTitle actions={r.manual_matched.length > 0 && <Button size="sm" variant="outline" loading={link.isPending} onClick={() => link.mutate()}><Link2 />連結手打引用</Button>}>內文引用檢查</CardTitle>
              {r.ok && <Notice tone="ok" className="mb-2">所有內文引用都對得到文獻庫。</Notice>}
              <Issues title="指向不存在的文獻" tone="bad" items={r.unknown_tokens} help="文獻可能已刪除。請改引其他來源。" />
              <Issues title="手打引用在文獻庫找不到" tone="bad" items={r.unmatched_manual} help="把文獻加入文獻庫，或刪除這個引用。" />
              <Issues title="待補內容" tone="warn" items={r.placeholders} help="樣板或 AI 留下的空缺。" />
              <Issues title="可能需要引用" tone="warn" items={r.uncited_claims} help="句子轉述他人研究，但沒有標註出處。" />
              <Issues title="手打但對得到的引用" tone="neutral" items={r.manual_matched} help="連結後會自動套用 APA 格式。" />
            </Card>
            <Card>
              <CardTitle sub="中文依筆畫、英文依字母排序。">參考文獻（{r.references.length}）</CardTitle>
              {r.references.length === 0 ? <Empty title="內文還沒有引用任何文獻" /> :
                <ol className="space-y-2.5 font-manuscript text-base">{r.references.map((x) => <li key={x.id} className="break-words"><p className="pl-8 -indent-8"><Rich text={x.text} /></p>
                  <p className="flex flex-wrap gap-1.5 pl-8 font-sans"><Badge>引用 {x.count} 次</Badge>{!x.verified && <Badge tone="warn">書目待核對</Badge>}{x.missing_fields.length > 0 && <Badge tone="warn">缺 {x.missing_fields.join("、")}</Badge>}</p></li>)}</ol>}
              {r.never_cited.length > 0 && <details className="mt-4 border-t border-line pt-3"><summary className="text-muted">文獻庫中尚未引用的 {r.never_cited.length} 筆（不會列入參考文獻）</summary><ul className="mt-2 space-y-1.5 font-manuscript">{r.never_cited.map((x) => <li key={x.id} className="break-words"><Rich text={x.text} /></li>)}</ul></details>}
            </Card>
          </div>
          <ExportCard ok={r.ok} />
        </div>)}</Load>
    </Page>
  )
}

function ExportCard({ ok }: { ok: boolean }) {
  const { slug } = useProject()
  const key = `cover:${slug}`
  const [f, setF] = useState<Record<string, string>>(() => ({ format: "docx", ...JSON.parse(localStorage.getItem(key) ?? "{}") }))
  const [force, setForce] = useState(false)
  const files = useGet<{ file: string; size: number; modified: string }[]>("/exports")
  const url = (n: string) => `/api/projects/${slug}/exports/${encodeURIComponent(n)}`
  const go = useSend<void, { file: string }>(() => ({ method: "POST", path: "/exports", body: { ...f, allow_issues: force } }), { success: "已匯出", onSuccess: (r) => { void download(url(r.file)) } })
  const inp = (k: string, label: string, ph = "") => <Field label={label}><Input value={f[k] ?? ""} placeholder={ph} onChange={(e) => { const n = { ...f, [k]: e.target.value }; setF(n); localStorage.setItem(key, JSON.stringify(n)) }} /></Field>
  return (
    <Card className="space-y-3">
      <CardTitle>匯出全文</CardTitle>
      <Field label="格式"><Select value={f.format} onChange={(e) => setF({ ...f, format: e.target.value })}><option value="docx">Word（台灣學位論文排版）</option><option value="md">Markdown</option><option value="odt">ODT（需 Pandoc）</option><option value="latex">LaTeX（需 Pandoc）</option><option value="html">HTML（需 Pandoc）</option></Select></Field>
      {f.format === "docx" && <>{inp("title", "論文題目", "留空則用專案名稱")}{inp("university", "校名")}{inp("department", "系所")}{inp("degree", "學位", "碩士論文")}{inp("author", "研究生")}{inp("advisor", "指導教授")}{inp("date", "日期", "中華民國 115 年 6 月")}</>}
      {!ok && <Checkbox checked={force} onCheckedChange={setForce} label="引用仍有錯誤，仍要匯出" />}
      <Button className="w-full" loading={go.isPending} disabled={!ok && !force} onClick={() => go.mutate()}><Download />匯出</Button>
      {!!files.data?.length && <ul className="space-y-1 border-t border-line pt-3 text-[13px]">{files.data.slice(0, 8).map((x) => <li key={x.file}><a className="break-all text-brand underline" href={url(x.file)}>{x.file}</a> <span className="text-muted">{Math.ceil(x.size / 1024)} KB</span></li>)}</ul>}
    </Card>
  )
}
