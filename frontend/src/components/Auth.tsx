import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { type FormEvent, type ReactNode, useEffect, useState } from "react"
import { toast } from "sonner"
import { Badge, Button, Card, CardTitle, Field, Input } from "@/components/ui"
import { request } from "@/lib/api"

export interface AuthStatus { required: boolean; has_password: boolean; authenticated: boolean }
export const useAuth = () => useQuery({ queryKey: ["auth"], queryFn: () => request<AuthStatus>("GET", "/auth"), staleTime: Infinity })

const Password = ({ label, value, onChange, fresh, hint, autoFocus }: { label: string; value: string; onChange: (v: string) => void; fresh?: boolean; hint?: string; autoFocus?: boolean }) => (
  <Field label={label} hint={hint}><Input type="password" required minLength={fresh ? 8 : undefined} maxLength={200} autoFocus={autoFocus}
    autoComplete={fresh ? "new-password" : "current-password"} value={value} onChange={(e) => onChange(e.target.value)} /></Field>
)

function SignIn({ setup }: { setup: boolean }) {
  const qc = useQueryClient()
  const [pw, setPw] = useState("")
  const [again, setAgain] = useState("")
  const [error, setError] = useState("")
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (setup && pw !== again) return setError("兩次輸入的密碼不同")
    try {
      const s = await (setup ? request<AuthStatus>("PUT", "/auth/password", { new_password: pw }) : request<AuthStatus>("POST", "/auth/login", { password: pw }))
      if (!s.authenticated) return setError("登入失敗，請重試")
      qc.setQueryData(["auth"], s)
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "auth" })
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-canvas p-4">
      <form onSubmit={send} className="w-full max-w-sm space-y-4 rounded-lg border border-line bg-surface p-6">
        <div><h1 className="text-xl font-bold">論文工作台</h1><p className="mt-1 text-sm text-muted">{setup ? "第一次在線上使用，請先設定密碼。" : "請輸入密碼登入。"}</p></div>
        <Password label="密碼" value={pw} onChange={setPw} fresh={setup} hint={setup ? "至少 8 個字元" : undefined} autoFocus />
        {setup && <Password label="再輸入一次" value={again} onChange={setAgain} fresh />}
        {error && <p role="alert" className="text-sm text-mark">{error}</p>}
        <Button type="submit" className="w-full">{setup ? "設定密碼並進入" : "登入"}</Button>
      </form>
    </div>
  )
}

/** 登入過期時只蓋上登入畫面、不卸載頁面，避免未儲存的文字消失 */
export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const { data, error } = useAuth()
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    const lost = () => qc.invalidateQueries({ queryKey: ["auth"] })
    window.addEventListener("auth-lost", lost)
    return () => window.removeEventListener("auth-lost", lost)
  }, [qc])
  useEffect(() => { if (data?.authenticated) setEntered(true) }, [data])
  if (!data) return error ? <p className="p-8 text-mark">{error.message}</p> : null
  return <>{(data.authenticated || entered) && <div inert={!data.authenticated}>{children}</div>}{!data.authenticated && <SignIn setup={!data.has_password} />}</>
}

export function LogoutButton() {
  const { data } = useAuth()
  const out = useMutation({ mutationFn: () => request("POST", "/auth/logout"), onSuccess: () => window.location.assign("/") })
  return data?.has_password ? <Button variant="outline" onClick={() => out.mutate()} loading={out.isPending}>登出</Button> : null
}

export function AuthCard() {
  const qc = useQueryClient()
  const { data } = useAuth()
  const [cur, setCur] = useState("")
  const [pw, setPw] = useState("")
  const done = (msg: string) => (s: AuthStatus) => { qc.setQueryData(["auth"], s); setCur(""); setPw(""); toast.success(msg) }
  const save = useMutation({ mutationFn: () => request<AuthStatus>("PUT", "/auth/password", { new_password: pw, current_password: cur }), onSuccess: done("已儲存密碼，其他裝置需重新登入") })
  const off = useMutation({ mutationFn: () => request<AuthStatus>("POST", "/auth/disable", { password: cur }), onSuccess: done("已關閉登入") })
  if (!data) return null
  return (
    <Card>
      <CardTitle actions={<Badge tone={data.has_password ? "ok" : "neutral"}>{data.has_password ? "已啟用" : "未啟用"}</Badge>}
        sub="擋住能連到這個網址的人。硬碟上的檔案不會加密。忘記密碼時，刪除 config/auth.json 即可重設。">登入密碼</CardTitle>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        {data.has_password && <Password label="目前密碼" value={cur} onChange={setCur} />}
        <Password label={data.has_password ? "新密碼" : "密碼"} value={pw} onChange={setPw} fresh hint="至少 8 個字元" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={save.isPending}>{data.has_password ? "更換密碼" : "啟用登入"}</Button>
          {data.has_password && !data.required && <Button type="button" variant="outline" disabled={!cur} loading={off.isPending} onClick={() => off.mutate()}>關閉登入</Button>}
          <LogoutButton />
        </div>
      </form>
    </Card>
  )
}
