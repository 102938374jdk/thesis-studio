import { useQueryClient } from "@tanstack/react-query"
import { lazy, type ReactNode, Suspense, useEffect, useRef } from "react"
import { useRuntime, WEB } from "./client"
import { firebaseConfig } from "./firebaseConfig"

const hasCloud = WEB && firebaseConfig !== null
const Account = lazy(() => import("./Account"))

export function AccountButton({ dark }: { dark?: boolean }) {
  return hasCloud ? <Suspense fallback={null}><Account dark={dark} /></Suspense> : null
}
export async function purgeCloud(archivedId: string) {
  if (hasCloud) await (await import("./cloud")).purge(archivedId)
}

const Screen = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="grid min-h-dvh place-items-center p-6"><div className="max-w-sm text-center" role="status">
    <h1 className="text-xl font-semibold">{title}</h1><div className="mt-2 text-muted">{children}</div>
  </div></div>
)

export function WebRoot({ children }: { children: ReactNode }) {
  const r = useRuntime()
  if (r.failed) return <Screen title="無法開啟">{r.failed}<p className="mt-3"><button className="underline" onClick={() => location.reload()}>重新整理</button></p></Screen>
  if (r.blocked) return <Screen title="已在另一個分頁開啟">為了避免互相覆蓋，一次只能開一個分頁。關掉另一個分頁後，這裡會自動繼續。</Screen>
  if (!r.ready) return <Screen title="論文工作台">{r.text || "啟動中"}…<p className="mt-2 text-[13px]">第一次開啟要下載工具，需要等一下；之後會快很多。</p></Screen>
  return <>
    {hasCloud ? <CloudScope>{children}</CloudScope> : children}
    {!r.stats && <p role="status" className="fixed bottom-3 left-1/2 z-30 -translate-x-1/2 whitespace-nowrap rounded-md border border-line bg-surface px-3 py-1.5 text-[13px] text-muted shadow-sm">{r.text || "背景載入統計工具"}…</p>}
  </>
}

/** 換帳號或從雲端更新內容後，整個畫面重新讀取 */
function CloudScope({ children }: { children: ReactNode }) {
  const Scope = useRef(lazy(async () => {
    const cloud = await import("./cloud")
    cloud.init()
    return { default: function Scope({ children }: { children: ReactNode }) {
      const { version } = cloud.useCloud()
      const qc = useQueryClient()
      useEffect(() => { if (version) void qc.invalidateQueries() }, [version, qc])
      return <>{children}</>
    } }
  })).current
  return <Suspense fallback={null}><Scope>{children}</Scope></Suspense>
}
