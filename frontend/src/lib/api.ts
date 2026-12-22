import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useParams } from "react-router-dom"
import { toast } from "sonner"
import { WEB, webFetch } from "@/web/client"

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let res: Response
  try {
    res = await (WEB ? webFetch : fetch)(`/api${path}`, {
      method,
      headers: body && !form ? { "Content-Type": "application/json" } : undefined,
      body: form ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (e) {
    if (WEB) throw e
    throw new Error("連不上本機後端，請確認 start.bat 的視窗還開著")
  }
  if (!res.ok) {
    if (res.status === 401) window.dispatchEvent(new Event("auth-lost"))
    const data = await res.json().catch(() => null)
    const d = data?.detail
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => `${x.loc?.slice(1).join(".")}：${x.msg}`).join("；") : `伺服器錯誤（${res.status}）`)
  }
  return res.json()
}

/** 目前專案的 slug 與路徑前綴 `/projects/<slug>` */
export function useProject() {
  const { slug = "" } = useParams()
  return { slug, base: `/projects/${slug}` }
}

/** 專案範圍 GET。path 例："/sources"。queryKey 為 [slug, path]。 */
export function useGet<T>(path: string | null) {
  const { slug, base } = useProject()
  return useQuery<T>({ queryKey: [slug, path], queryFn: () => request<T>("GET", base + path), enabled: path !== null && !!slug })
}

/** 專案範圍寫入；成功後讓該專案所有查詢失效重抓。 */
export function useSend<V = void, T = unknown>(
  fn: (v: V) => { method: "POST" | "PUT" | "PATCH" | "DELETE"; path: string; body?: unknown },
  opts: { success?: string | ((data: T) => string); onSuccess?: (data: T, v: V) => void } = {},
) {
  const { slug, base } = useProject()
  const qc = useQueryClient()
  return useMutation<T, Error, V>({
    mutationFn: (v) => { const r = fn(v); return request<T>(r.method, base + r.path, r.body) },
    onSuccess: (data, v) => {
      qc.invalidateQueries({ queryKey: [slug] })
      qc.invalidateQueries({ queryKey: ["projects"] })
      if (opts.success) toast.success(typeof opts.success === "function" ? opts.success(data) : opts.success)
      opts.onSuccess?.(data, v)
    },
  })
}
