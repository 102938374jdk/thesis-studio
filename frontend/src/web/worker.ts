/// <reference lib="webworker" />
// Python 後端（FastAPI）在這個 Worker 內執行；檔案存在瀏覽器的 IndexedDB。
import runtime from "./runtime.json"

declare const __PY_HASH__: string
const CDN = `https://cdn.jsdelivr.net/pyodide/v${runtime.version}/full/`
type Msg = { id: number; op: string; args: unknown[] }
/* eslint-disable @typescript-eslint/no-explicit-any */
let py: any, web: any

const post = (m: unknown, transfer: Transferable[] = []) => (self as unknown as DedicatedWorkerGlobalScope).postMessage(m, transfer)
const stage = (text: string, ready?: "core" | "stats" | "failed") => post({ stage: text, ready })

async function unzip(name: string) {
  const r = await fetch(`${import.meta.env.BASE_URL}py/${name}.zip?v=${__PY_HASH__}`)
  if (!r.ok) throw new Error(`下載失敗（${name}，${r.status}）`)
  py.unpackArchive(new Uint8Array(await r.arrayBuffer()), "zip", { extractDir: "/" })
}
const packages = (list: string[]) => py.loadPackage(list, { messageCallback() {}, errorCallback: console.error, checkIntegrity: true })
const brief = (e: unknown) => String((e as Error)?.message ?? e).trim().split("\n").pop()!
const syncfs = (load: boolean) => new Promise<void>((ok, no) => py.FS.syncfs(load, (e: Error | null) => (e ? no(e) : ok())))

async function boot() {
  stage("下載 Python 執行環境")
  const { loadPyodide } = await import(/* @vite-ignore */ `${CDN}pyodide.mjs`)
  py = await loadPyodide({ indexURL: CDN })
  stage("載入寫作與文獻功能")
  await Promise.all([packages(runtime.core), unzip("app")])
  await unzip("pyc-core")
  py.FS.mkdirTree("/data")
  py.FS.mount(py.FS.filesystems.IDBFS, {}, "/data")
  await syncfs(true)
  py.runPython(`import sys
sys.path[:0] = ["/thesis/backend", "/thesis/site"]`)
  web = py.pyimport("app.web")
  web.use_home("guest")
  web._get_app()?.destroy?.()
  stage("", "core")
}

async function bootStats() {
  await core
  stage("背景載入統計工具")
  await Promise.all([packages(runtime.stats), unzip("pyc-stats")])
  await enqueue(async () => web.load_stats())
  stage("", "stats")
  await Promise.all([packages(runtime.cfa), unzip("pyc-cfa")])
}

// Python 只有一條執行緒，依序執行；統計相關的請求等統計工具載好
let tail: Promise<unknown> = Promise.resolve()
function enqueue<T>(f: () => Promise<T>): Promise<T> {
  const p = tail.then(f)
  tail = p.catch(() => {})
  return p
}
const STATS = /^\/api\/(analysis-kinds|projects\/(demo$|[^/]+\/(datasets|analyses|search)))/
const core = boot()
const stats = bootStats()
stats.catch(() => {})
core.catch((e) => { console.error(e); stage(brief(e), "failed") })
const cfa = stats

const js = (v: any) => { const r = v?.toJs ? v.toJs({ dict_converter: Object.fromEntries }) : v; v?.destroy?.(); return r }

async function http(method: string, path: string, type: string | null, body: ArrayBuffer | null) {
  if (STATS.test(path)) await stats
  if (body && /\/analyses/.test(path) && /"(cfa|sem)"/.test(new TextDecoder().decode(body))) await cfa
  return enqueue(async () => {
    const headers = py.toPy(type ? [["content-type", type]] : [])
    const data = py.toPy(new Uint8Array(body ?? new ArrayBuffer(0)))
    const res = await web.handle(method, path, headers, data.tobytes())
    const [status, hdr, bytes] = js(res)
    headers.destroy(); data.destroy()
    if (method !== "GET") await syncfs(false) // 寫進 IndexedDB 後才回覆「已儲存」
    return { status, headers: hdr, body: (bytes as Uint8Array).slice().buffer }
  })
}

/** 直接呼叫 app.web 的同步函式；bytes 參數以 Uint8Array 傳入 */
async function call(name: string, args: unknown[], write: boolean) {
  await core
  return enqueue(async () => {
    const conv = args.map((a) => (a instanceof Uint8Array ? py.toPy(a).tobytes() : a ?? undefined))
    try {
      return js(web[name](...conv))
    } finally {
      if (write) await syncfs(false)
    }
  })
}

self.onmessage = async ({ data: { id, op, args } }: MessageEvent<Msg>) => {
  try {
    await core
    const r = op === "http" ? await http(...(args as Parameters<typeof http>)) : await call(...(args as Parameters<typeof call>))
    post({ id, result: r })
  } catch (e) {
    console.error(e)
    post({ id, error: brief(e) })
  }
}
