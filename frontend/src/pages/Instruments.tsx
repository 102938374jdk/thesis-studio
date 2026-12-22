import { Download } from "lucide-react"
import { useState } from "react"
import { useSearchParams } from "react-router-dom"
import { Cvi } from "@/components/instruments/Cvi"
import { Items, SpecForm } from "@/components/instruments/Editor"
import { ResearchDocs } from "@/components/instruments/ResearchDocs"
import type { Instrument } from "@/components/instruments/util"
import { Load, Page } from "@/components/shared"
import { Button, Confirm, Dialog, Empty, Field, Input, Select, Tabs } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"
import { cn } from "@/lib/utils"

const KINDS = { scale: "量表", interview: "訪談大綱" }

export default function Instruments() {
  const [sp, setSp] = useSearchParams()
  return (
    <Page title="研究工具與表格" sub="量表題項、專家效度、訪談大綱，以及同意書、邀請函和各種紀錄表。">
      <Tabs value={sp.get("tab") ?? "tools"} onValueChange={(tab) => setSp({ tab }, { replace: true })} tabs={[{ value: "tools", label: "問卷與訪談大綱", content: <Tools /> }, { value: "docs", label: "同意書與表格", content: <ResearchDocs /> }]} />
    </Page>
  )
}

function Tools() {
  const { base } = useProject()
  const q = useGet<Instrument[]>("/instruments")
  const [picked, setPicked] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState("")
  const [kind, setKind] = useState<Instrument["kind"]>("scale")
  const [del, setDel] = useState<Instrument | null>(null)
  const create = useSend<void, Instrument>(() => ({ method: "POST", path: "/instruments", body: { name, kind, spec: {} } }),
    { success: "已建立", onSuccess: (d) => { setPicked(d.id); setCreating(false); setName("") } })
  const remove = useSend<number>((id) => ({ method: "DELETE", path: `/instruments/${id}` }), { success: "已刪除" })
  const inst = q.data?.find((i) => i.id === picked) ?? q.data?.[0]
  const exportLink = (k: string, label: string) => (
    <Button asChild size="sm" variant="outline"><a href={`/api${base}/instruments/${inst!.id}/export?kind=${k}`}><Download />{label}</a></Button>
  )

  return (
    <>
      {!!q.data?.length && <div className="mb-3 flex justify-end"><Button onClick={() => setCreating(true)}>新增研究工具</Button></div>}
      <Load q={q}>{(list) => !inst ? <Empty title="還沒有研究工具" action={<Button onClick={() => setCreating(true)}>新增研究工具</Button>}>可建立量表或訪談大綱。</Empty> : (
        <div className="grid items-start gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <ul className="space-y-1">
            {list.map((i) => (
              <li key={i.id}>
                <button type="button" aria-current={i.id === inst.id} onClick={() => setPicked(i.id)}
                  className={cn("w-full rounded-md border border-line bg-surface px-3 py-2 text-left break-words", i.id === inst.id && "border-brand bg-brand-soft")}>
                  <span className="block font-medium">{i.name}</span>
                  <span className="text-[13px] text-muted">{KINDS[i.kind]}，{i.items.length} 題</span>
                </button>
              </li>
            ))}
          </ul>
          <div key={inst.id} className="min-w-0">
            <div className="mb-3 flex flex-wrap justify-end gap-2">
              {inst.items.length > 0 && (inst.kind === "scale" ? <>{exportLink("survey", "匯出問卷")}{exportLink("cvi_form", "匯出審查表")}</> : exportLink("interview", "匯出訪談大綱"))}
              <Button size="sm" variant="danger" onClick={() => setDel(inst)}>刪除</Button>
            </div>
            <Tabs tabs={[
              { value: "items", label: inst.kind === "scale" ? "題項" : "題目與追問", content: <Items inst={inst} /> },
              { value: "spec", label: inst.kind === "scale" ? "構面與定義" : "主題與問題", content: <SpecForm inst={inst} /> },
              ...(inst.kind === "scale" ? [{ value: "cvi", label: "CVI", content: <Cvi inst={inst} /> }] : []),
            ]} />
          </div>
        </div>
      )}</Load>
      <Dialog open={creating} onOpenChange={setCreating} title="新增研究工具">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
          <Field label="名稱"><Input required value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="類型" hint="建立後先到設定分頁填寫定義或研究問題"><Select value={kind} onChange={(e) => setKind(e.target.value as Instrument["kind"])}>
            <option value="scale">量表</option><option value="interview">訪談大綱</option>
          </Select></Field>
          <div className="flex justify-end"><Button type="submit" disabled={!name.trim()} loading={create.isPending}>建立</Button></div>
        </form>
      </Dialog>
      <Confirm open={!!del} onOpenChange={(o) => !o && setDel(null)} title="刪除研究工具" confirmLabel="刪除" onConfirm={() => del && remove.mutate(del.id)}>
        「{del?.name}」的題項與專家評分會永久刪除。
      </Confirm>
    </>
  )
}
