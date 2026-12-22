import { useState } from "react"
import { toast } from "sonner"
import { DiffView, Load, Page } from "@/components/shared"
import { Badge, Button, Card, CardTitle, Confirm, Empty, Field, Input, Select } from "@/components/ui"
import { useGet, useSend } from "@/lib/api"

interface Commit { hash: string; date: string; message: string }
interface History { current: string; branches: string[]; commits: Commit[] }
interface FileDiff { file: string; before: string; after: string }

const when = (d: string) => new Date(d).toLocaleString("zh-TW", { dateStyle: "short", timeStyle: "short" })
const chapter = (f: string) => `第 ${Number(f.match(/\d+/)?.[0])} 章`

function Compare({ commits, a, b, setA, setB }: { commits: Commit[]; a: string; b: string; setA: (v: string) => void; setB: (v: string) => void }) {
  const diff = useGet<FileDiff[]>(`/versions/diff?a=${a}${b && `&b=${b}`}`)
  const options = commits.map((c) => <option key={c.hash} value={c.hash}>{when(c.date)} {c.message}</option>)
  return (
    <Card>
      <CardTitle sub="刪除以紅底刪除線，新增以綠底底線標示">版本比較</CardTitle>
      <div className="mb-3 grid gap-3 sm:grid-cols-2">
        <Field label="舊版"><Select value={a} onChange={(e) => setA(e.target.value)}>{options}</Select></Field>
        <Field label="新版"><Select value={b} onChange={(e) => setB(e.target.value)}><option value="">目前稿</option>{options}</Select></Field>
      </div>
      <Load q={diff}>{(files) => !files.length ? <p className="text-muted">兩者正文相同。</p> : (
        <div className="space-y-4">{files.map((f) => (
          <section key={f.file}>
            <h3 className="mb-1 font-medium">{chapter(f.file)}</h3>
            <DiffView before={f.before} after={f.after} className="max-h-[60dvh] overflow-y-auto break-words" />
          </section>
        ))}</div>
      )}</Load>
    </Card>
  )
}

export default function Versions() {
  const q = useGet<History>("/versions")
  const [message, setMessage] = useState("")
  const [branch, setBranch] = useState("")
  const [a, setA] = useState("")
  const [b, setB] = useState("")
  const [restoring, setRestoring] = useState<Commit | null>(null)
  const [switching, setSwitching] = useState<string | null>(null)
  const snapshot = useSend<void, { changed: boolean }>(() => ({ method: "POST", path: "/versions", body: { message } }), {
    onSuccess: (d) => { toast[d.changed ? "success" : "info"](d.changed ? "已建立快照" : "正文沒有變更，未建立快照"); if (d.changed) setMessage("") },
  })
  const restore = useSend<string>((ref) => ({ method: "POST", path: "/versions/restore", body: { ref } }), { success: "已還原" })
  const create = useSend<void>(() => ({ method: "POST", path: "/branches", body: { name: branch.trim() } }), { success: "分支已建立並切換", onSuccess: () => setBranch("") })
  const change = useSend<string>((name) => ({ method: "POST", path: "/branches/switch", body: { name } }), { success: "已切換分支" })

  return (
    <Page title="版本" sub="只追蹤論文正文；文獻檔、資料集與逐字稿不進版本歷史。">
      <Load q={q}>{(h) => {
        const old = h.commits.find((c) => c.hash === a)?.hash ?? h.commits[0]?.hash
        return (
          <div className="grid items-start gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
            <div className="min-w-0 space-y-4">
              <Card>
                <CardTitle>建立快照</CardTitle>
                <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); snapshot.mutate() }}>
                  <Input aria-label="快照說明" className="min-w-0" placeholder="這次改了什麼" value={message} onChange={(e) => setMessage(e.target.value)} />
                  <Button type="submit" loading={snapshot.isPending}>建立</Button>
                </form>
              </Card>
              <Card>
                <CardTitle sub={`目前：${h.current}`}>分支</CardTitle>
                <Field label="切換分支"><Select value={h.current} disabled={change.isPending} onChange={(e) => setSwitching(e.target.value)}>
                  {[...new Set([h.current, ...h.branches])].map((n) => <option key={n}>{n}</option>)}
                </Select></Field>
                <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
                  <Input aria-label="新分支名稱" className="min-w-0" placeholder="新分支名稱" value={branch} onChange={(e) => setBranch(e.target.value)} />
                  <Button type="submit" variant="outline" disabled={!branch.trim()} loading={create.isPending}>建立</Button>
                </form>
              </Card>
              <Card>
                <CardTitle>歷史（{h.commits.length}）</CardTitle>
                {!h.commits.length && <p className="text-muted">還沒有快照。</p>}
                <ul className="max-h-[50dvh] overflow-y-auto">{h.commits.map((c, i) => (
                  <li key={c.hash} className="border-t border-line py-2 first:border-0">
                    <p className="font-medium break-words">{c.message} {i === 0 && <Badge tone="brand">最新</Badge>}</p>
                    <p className="text-[13px] text-muted">{when(c.date)}　{c.hash.slice(0, 7)}</p>
                    <div className="mt-1 flex gap-2">
                      <Button size="sm" variant="outline" onClick={() => { setA(c.hash); setB("") }}>與目前稿比較</Button>
                      <Button size="sm" variant="ghost" disabled={restore.isPending} onClick={() => setRestoring(c)}>還原</Button>
                    </div>
                  </li>
                ))}</ul>
              </Card>
            </div>
            <div className="min-w-0">
              {old ? <Compare commits={h.commits} a={old} b={h.commits.some((c) => c.hash === b) ? b : ""} setA={setA} setB={setB} />
                : <Empty title="沒有可比較的版本">建立第一個快照後即可比較。</Empty>}
            </div>
          </div>
        )
      }}</Load>
      <Confirm open={!!restoring} onOpenChange={(o) => !o && setRestoring(null)} title="還原版本" confirmLabel="還原" onConfirm={() => restoring && restore.mutate(restoring.hash)}>
        正文會回到「{restoring?.message}」。還原前會先自動快照目前稿，之後仍可換回。
      </Confirm>
      <Confirm open={!!switching} onOpenChange={(o) => !o && setSwitching(null)} title="切換分支" confirmLabel="切換" onConfirm={() => switching && change.mutate(switching)}>
        會先自動快照目前稿，再把正文換成「{switching}」分支的內容。
      </Confirm>
    </Page>
  )
}
