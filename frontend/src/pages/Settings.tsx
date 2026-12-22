import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { toast } from "sonner"
import { AuthCard } from "@/components/Auth"
import { Load, Page } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Field, Input, Notice, Select, Switch } from "@/components/ui"
import { request, useSend } from "@/lib/api"
import { WEB } from "@/web/client"

interface S {
  settings: { provider: string; anthropic_model: string; openai_base_url: string; openai_model: string; cli_preset: string; timeout_seconds: number; strict_grounding: boolean; allow_sensitive_to_llm: boolean }
  provider: { ready: boolean; detail: string; is_ai: boolean; is_local: boolean }; embedding: string; pandoc: boolean
}

export default function Settings() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => request<S>("GET", "/settings") })
  return <Page title="設定" sub={WEB ? "套用到所有專案。" : "套用到所有專案。API Key 只從環境變數讀取，不會寫入任何檔案。"}><Load q={q}>{(d) => <Form data={d} />}</Load></Page>
}

function Form({ data }: { data: S }) {
  const qc = useQueryClient()
  const [s, setS] = useState(data.settings)
  useEffect(() => setS(data.settings), [data])
  const up = (p: Partial<S["settings"]>) => setS((x) => ({ ...x, ...p }))
  const save = useMutation({ mutationFn: () => request<S>("PUT", "/settings", s), onSuccess: (r) => { qc.setQueryData(["settings"], r); toast.success("已儲存") } })
  const test = useMutation({ mutationFn: () => request<{ reply: string }>("POST", "/settings/test"), onSuccess: (r) => toast.success(`回應：${r.reply}`) })
  const reindex = useSend<void, { chunks: number }>(() => ({ method: "POST", path: "/search/reindex" }), { success: (r) => `已重建 ${r.chunks} 個片段` })
  const external = s.provider === "anthropic" || s.provider === "cli" || (s.provider === "openai_compatible" && !/localhost|127\.0\.0\.1/.test(s.openai_base_url))
  return (
    <div className="max-w-2xl space-y-5">
      {WEB && <Notice tone="neutral">網頁版用規則與樣板產生草稿，不會把內容傳給任何 AI。要用 AI 改寫，請用電腦上的本機版：在首頁匯出 zip，再到本機版匯入。</Notice>}
      {!WEB && <Card className="space-y-4">
        <CardTitle actions={<Badge tone={data.provider.ready ? "ok" : "bad"}>{data.provider.ready ? "可用" : "無法使用"}</Badge>} sub={data.provider.detail}>AI 提供者</CardTitle>
        <Field label="來源"><Select value={s.provider} onChange={(e) => up({ provider: e.target.value })}>
          <option value="offline">離線樣板（不使用 AI）</option><option value="cli">本機 CLI（使用已登入的訂閱）</option><option value="anthropic">Anthropic API</option><option value="openai_compatible">OpenAI 相容端點（含 Ollama）</option></Select></Field>
        {s.provider === "cli" && <Field label="CLI"><Select value={s.cli_preset} onChange={(e) => up({ cli_preset: e.target.value })}><option value="claude">Claude Code</option><option value="codex">Codex</option><option value="gemini">Gemini CLI</option></Select></Field>}
        {s.provider === "anthropic" && <Field label="模型" hint="需要環境變數 ANTHROPIC_API_KEY"><Input value={s.anthropic_model} onChange={(e) => up({ anthropic_model: e.target.value })} /></Field>}
        {s.provider === "openai_compatible" && <><Field label="端點網址" hint="Ollama 預設 http://localhost:11434/v1；雲端端點需要環境變數 OPENAI_API_KEY"><Input value={s.openai_base_url} onChange={(e) => up({ openai_base_url: e.target.value })} /></Field>
          <Field label="模型名稱"><Input value={s.openai_model} onChange={(e) => up({ openai_model: e.target.value })} /></Field></>}
        {external && <Notice>這個來源會把章節設定、草稿正文、文獻摘要與節錄送到外部服務。逐字稿預設不會送出，但已寫進草稿的受訪者原話會。</Notice>}
        <Field label="逾時（秒）"><Input type="number" min={5} max={1800} value={s.timeout_seconds} onChange={(e) => up({ timeout_seconds: +e.target.value })} className="w-32" /></Field>
        <Switch checked={s.strict_grounding} onCheckedChange={(v) => up({ strict_grounding: v })} label={<>嚴格引用檢查<span className="block text-xs text-muted">提案含有庫外文獻時禁止採納。建議保持開啟。</span></>} />
        <Switch checked={s.allow_sensitive_to_llm} onCheckedChange={(v) => up({ allow_sensitive_to_llm: v })} label={<>允許把逐字稿送到外部 AI<span className="block text-xs text-muted">開啟前請確認研究倫理審查與知情同意書允許。</span></>} />
        <div className="flex gap-2"><Button onClick={() => save.mutate()} loading={save.isPending}>儲存</Button><Button variant="outline" onClick={() => test.mutate()} loading={test.isPending}>測試已儲存的設定</Button></div>
      </Card>}
      {!WEB && <AuthCard />}
      {!WEB && <Card><CardTitle actions={<Button variant="outline" size="sm" loading={reindex.isPending} onClick={() => reindex.mutate()}>重建目前專案索引</Button>}>本機元件</CardTitle>
        <dl className="grid grid-cols-[8rem_1fr] gap-y-1.5"><dt className="text-muted">向量檢索</dt><dd>{data.embedding === "hash" ? "字面相似（離線內建）" : data.embedding}</dd><dt className="text-muted">Pandoc</dt><dd>{data.pandoc ? "已安裝" : "未安裝；docx 與 Markdown 匯出不受影響"}</dd></dl></Card>}
    </div>
  )
}
