import { Cloud, CloudAlert, CloudOff, Lock, RefreshCw } from "lucide-react"
import { type FormEvent, useState } from "react"
import { toast } from "sonner"
import { Button, Checkbox, Dialog, Field, Input } from "@/components/ui"
import { cn } from "@/lib/utils"
import * as cloud from "./cloud"

/** 表單送出：顯示錯誤、避免重複送出 */
function useSubmit() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const run = async (f: () => Promise<unknown>) => {
    setBusy(true); setError("")
    try { await f(); return true } catch (e) { setError(cloud.explain(e)); return false } finally { setBusy(false) }
  }
  return { busy, error, setError, run }
}
const Err = ({ children }: { children: string }) => children ? <p role="alert" className="text-sm text-mark">{children}</p> : null
const Secret = ({ label, hint, value, set, fresh, min }: { label: string; hint?: string; value: string; set: (v: string) => void; fresh?: boolean; min?: number }) => (
  <Field label={label} hint={hint}><Input type="password" required minLength={min} value={value} onChange={(e) => set(e.target.value)} autoComplete={fresh ? "new-password" : "current-password"} /></Field>
)

export default function Account({ dark }: { dark?: boolean }) {
  const s = cloud.useCloud()
  const [open, setOpen] = useState(false)
  const [Icon, label] = !s.user ? [CloudOff, "登入"] as const
    : s.need ? [Lock, "解鎖雲端資料"] as const
    : s.status === "error" ? [CloudAlert, "尚未同步"] as const
    : s.status === "ok" ? [Cloud, `已同步 ${s.at}`] as const : [RefreshCw, "同步中"] as const
  const cls = dark
    ? "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 whitespace-nowrap text-white/80 hover:bg-white/10 hover:text-white [&_svg]:size-4 [&_svg]:shrink-0"
    : ""
  return <>
    {dark ? <button type="button" className={cls} onClick={() => setOpen(true)}><Icon />{label}</button>
      : <Button variant="outline" onClick={() => setOpen(true)}><Icon />{label}</Button>}
    {open && (!s.user ? <Login onClose={() => setOpen(false)} /> : !s.need && !s.recovery && <Panel onClose={() => setOpen(false)} />)}
    {s.user && s.recovery ? <Recovery code={s.recovery} /> : s.need && <Unlock create={s.need === "create"} />}
  </>
}

function Login({ onClose }: { onClose: () => void }) {
  const [mode, setMode] = useState<"login" | "register" | "reset">("login")
  const [mail, setMail] = useState("")
  const [pw, setPw] = useState("")
  const f = useSubmit()
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (mode === "reset") { if (await f.run(() => cloud.resetPassword(mail))) { toast.success("如果這個 email 有註冊，重設信已寄出"); setMode("login") } }
    else if (await f.run(() => (mode === "login" ? cloud.login : cloud.register)(mail, pw))) onClose()
  }
  const go = (m: typeof mode) => { setMode(m); f.setError("") }
  return (
    <Dialog open onOpenChange={onClose} title={{ login: "登入", register: "建立帳號", reset: "重設密碼" }[mode]}
      description={mode === "reset" ? "重設後，要用備援碼或舊密碼才能解開之前的資料。" : "論文會先在這台裝置加密，再同步到你的帳號。不登入也能用，但資料只留在這個瀏覽器。"}>
      {mode !== "reset" && <>
        <Button variant="outline" className="w-full" disabled={f.busy} onClick={async () => { if (await f.run(cloud.google)) onClose() }}>用 Google 登入</Button>
        <p className="my-3 text-center text-[13px] text-muted">或用 email</p></>}
      <form onSubmit={submit} className="space-y-3">
        <Field label="Email"><Input type="email" required value={mail} onChange={(e) => setMail(e.target.value)} autoComplete="email" /></Field>
        {mode !== "reset" && <Secret label="密碼" hint={mode === "register" ? "至少 8 個字元" : undefined} value={pw} set={setPw} fresh={mode === "register"} min={mode === "register" ? 8 : undefined} />}
        <Err>{f.error}</Err>
        <Button type="submit" className="w-full" loading={f.busy}>{{ login: "登入", register: "建立帳號", reset: "寄重設信" }[mode]}</Button>
      </form>
      <div className="mt-3 flex justify-between text-[13px]">
        <button type="button" className="underline" onClick={() => go(mode === "login" ? "register" : "login")}>{mode === "login" ? "還沒有帳號" : "回到登入"}</button>
        {mode === "login" && <button type="button" className="underline" onClick={() => go("reset")}>忘記密碼</button>}
      </div>
    </Dialog>
  )
}

function Unlock({ create }: { create: boolean }) {
  const [a, setA] = useState("")
  const [b, setB] = useState("")
  const f = useSubmit()
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (create && a !== b) return f.setError("兩次輸入的不一樣")
    await f.run(() => (create ? cloud.create : cloud.unlock)(a))
  }
  return (
    <Dialog open onOpenChange={() => {}} title={create ? "設定資料密碼" : "解鎖你的資料"}
      description={create ? "這組密碼用來加密你的論文，換新裝置時要輸入一次。它和 Google 密碼無關，網站維護者也看不到。" : "請輸入資料密碼（email 帳號則是登入密碼；剛重設過請輸入舊密碼），或輸入備援碼。"}>
      <form onSubmit={submit} className="space-y-3">
        <Secret label={create ? "資料密碼" : "密碼或備援碼"} hint={create ? "至少 10 個字元" : undefined} value={a} set={setA} fresh={create} min={create ? 10 : undefined} />
        {create && <Secret label="再輸入一次" value={b} set={setB} fresh />}
        <Err>{f.error}</Err>
        <div className="flex justify-between gap-2">
          <Button type="button" variant="outline" disabled={f.busy} onClick={() => void f.run(() => cloud.logout(false))}>登出</Button>
          <Button type="submit" loading={f.busy}>{create ? "設定" : "解鎖"}</Button>
        </div>
      </form>
    </Dialog>
  )
}

function Recovery({ code }: { code: string }) {
  const [ok, setOk] = useState(false)
  return (
    <Dialog open onOpenChange={() => {}} title="你的備援碼" description="忘記密碼時，只有這組備援碼能救回論文。請抄下來或存進密碼管理工具，不要給別人。舊的備援碼會失效。">
      <p className="rounded-md border border-line bg-sunken p-3 text-center font-mono text-lg wrap-anywhere select-all">{code}</p>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <Button variant="outline" onClick={() => navigator.clipboard.writeText(code).then(() => toast.success("已複製"), () => toast.error("無法複製，請手動抄下"))}>複製</Button>
        <Checkbox checked={ok} onCheckedChange={setOk} label="我已經存好了" />
        <Button disabled={!ok} onClick={cloud.closeRecovery}>完成</Button>
      </div>
    </Dialog>
  )
}

function Panel({ onClose }: { onClose: () => void }) {
  const s = cloud.useCloud()
  const f = useSubmit()
  const [step, setStep] = useState<"" | "logout" | "delete">("")
  const [pw, setPw] = useState("")
  const isPw = s.user?.providerData.some((p) => p.providerId === "password")
  const done = async (job: () => Promise<unknown>, msg: string) => { if (await f.run(job)) { toast.success(msg); onClose() } }
  return (
    <Dialog open onOpenChange={onClose} title="帳號與同步" description={s.user?.email ?? ""}>
      <div className="space-y-4">
        <p className={cn(s.status === "error" && "text-mark")}>{s.status === "ok" ? `已同步 ${s.at}` : s.status === "error" ? "還沒同步到雲端，資料仍在這台裝置。" : "同步中"}{s.message && <span className="block text-[13px]">{s.message}</span>}</p>
        <p className="text-[13px] text-muted">論文、資料集、逐字稿與版本紀錄都會加密同步。文獻的 PDF 原檔只留在上傳的那台裝置，擷取出的文字會同步。</p>
        {step === "" && <div className="flex flex-wrap gap-2">
          <Button loading={s.status === "syncing"} onClick={() => void cloud.sync()}>立即同步</Button>
          <Button variant="outline" onClick={() => void f.run(cloud.renewRecovery)} disabled={f.busy}>換一組備援碼</Button>
          <Button variant="outline" onClick={() => setStep("logout")}>登出</Button>
          <Button variant="ghost" onClick={() => setStep("delete")}>刪除帳號</Button>
        </div>}
        {step === "logout" && <div className="space-y-3 rounded-md border border-line p-3">
          <p>公用電腦請選「登出並清除」。清除後這台裝置不留論文，PDF 原檔也會一起刪掉。{s.status !== "ok" && <b className="block text-mark">目前還沒同步完成，不能清除。</b>}</p>
          <div className="flex flex-wrap gap-2">
            <Button loading={f.busy} onClick={() => void done(() => cloud.logout(false), "已登出")}>登出</Button>
            <Button variant="danger" disabled={f.busy || s.status !== "ok"} onClick={() => void done(async () => {
              await cloud.sync()
              if (!cloud.isSynced()) throw new Error("還有內容沒同步完成，請稍後再試")
              await cloud.logout(true)
            }, "已登出並清除")}>登出並清除這台裝置</Button>
            <Button variant="ghost" onClick={() => setStep("")}>取消</Button>
          </div></div>}
        {step === "delete" && <form className="space-y-3 rounded-md border border-line p-3" onSubmit={(e) => { e.preventDefault(); void done(() => cloud.deleteAccount(pw), "帳號與雲端資料已刪除") }}>
          <p>會刪除帳號和雲端上的所有論文，無法復原。這台裝置上的專案會保留，改成未登入狀態使用。</p>
          {isPw && <Secret label="登入密碼" value={pw} set={setPw} />}
          <div className="flex gap-2"><Button type="submit" variant="danger" loading={f.busy}>永久刪除帳號</Button><Button type="button" variant="ghost" onClick={() => setStep("")}>取消</Button></div>
        </form>}
        <Err>{f.error}</Err>
      </div>
    </Dialog>
  )
}
