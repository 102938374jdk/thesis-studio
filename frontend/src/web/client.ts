// 網頁版：把 /api 請求轉給 Worker 內的 Python 後端
import { useSyncExternalStore } from "react"

export const WEB = import.meta.env.MODE === "web"
type State = { ready: boolean; stats: boolean; text: string; failed?: string; blocked?: boolean }
let state: State = { ready: !WEB, stats: !WEB, text: "" }
const subs = new Set<() => void>()
const set = (p: Partial<State>) => { state = { ...state, ...p }; subs.forEach((f) => f()) }
export const useRuntime = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f) }, () => state)

let worker: Worker | null = null
let seq = 0
const waiting = new Map<number, { ok: (v: never) => void; no: (e: Error) => void }>()

function start() {
  worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" })
  worker.onmessage = ({ data }) => {
    if ("stage" in data) {
      if (data.ready === "failed") set({ failed: data.stage })
      else set({ text: data.stage, ready: state.ready || data.ready === "core", stats: state.stats || data.ready === "stats" })
      return
    }
    const w = waiting.get(data.id)
    waiting.delete(data.id)
    if (data.error !== undefined) w?.no(new Error(data.error))
    else w?.ok(data.result as never)
  }
  worker.onerror = () => set({ failed: "無法啟動執行環境，請更新瀏覽器後再試" })
}

/** 同一時間只讓一個分頁開啟，避免兩個分頁互相覆蓋資料 */
export function boot() {
  if (!WEB) return
  void navigator.storage?.persist?.()
  void navigator.locks.request("thesis-studio", { ifAvailable: true }, (lock) => {
    if (lock) { start(); return new Promise(() => {}) }
    set({ blocked: true })
    void navigator.locks.request("thesis-studio", () => { set({ blocked: false }); start(); return new Promise(() => {}) })
  })
  // 下載連結（<a href="/api/…">）改由 Worker 產生檔案
  addEventListener("click", (e) => {
    const a = (e.target as Element).closest?.<HTMLAnchorElement>('a[href^="/api/"]')
    if (!a) return
    e.preventDefault()
    void download(a.getAttribute("href")!)
  })
}

function ask<T>(op: string, args: unknown[], transfer: Transferable[] = []): Promise<T> {
  return new Promise<T>((ok, no) => {
    const id = ++seq
    waiting.set(id, { ok: ok as (v: never) => void, no })
    worker!.postMessage({ id, op, args }, transfer)
  })
}
/** 直接呼叫 backend/app/web.py 的函式；write=true 會等資料寫進瀏覽器儲存空間 */
export const py = <T,>(name: string, args: unknown[] = [], write = false) => ask<T>("call", [name, args, write])

const writes = new Set<() => void>()
export const onWrite = (f: () => void) => { writes.add(f); return () => writes.delete(f) }

export async function webFetch(path: string, init: { method: string; headers?: Record<string, string>; body?: BodyInit }): Promise<Response> {
  const req = init.body === undefined ? null : new Response(init.body)
  const body = req ? await req.arrayBuffer() : null
  const type = init.headers?.["Content-Type"] ?? req?.headers.get("content-type") ?? null
  const r = await ask<{ status: number; headers: Record<string, string>; body: ArrayBuffer }>("http", [init.method, path, type, body], body ? [body] : [])
  if (init.method !== "GET" && r.status < 400) writes.forEach((f) => f())
  return new Response(r.body, { status: r.status, headers: r.headers })
}

/** 下載 /api 產生的檔案；本機版交給瀏覽器處理 */
export async function download(path: string) {
  if (!WEB) { location.href = path; return }
  const { toast } = await import("sonner")
  const wait = toast.loading("正在準備檔案…")
  try {
    const r = await webFetch(path, { method: "GET" })
    if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? "下載失敗")
    const cd = r.headers.get("content-disposition") ?? ""
    const name = decodeURIComponent(/filename\*=utf-8''([^;]+)/i.exec(cd)?.[1] ?? /filename="?([^";]+)/.exec(cd)?.[1] ?? path.split("/").pop()!)
    const a = document.createElement("a")
    a.href = URL.createObjectURL(await r.blob())
    a.download = name
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 60_000)
  } catch (e) { toast.error((e as Error).message) } finally { toast.dismiss(wait) }
}
