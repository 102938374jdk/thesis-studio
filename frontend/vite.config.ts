import { createHash } from "node:crypto"
import { existsSync, readFileSync } from "node:fs"
import path from "node:path"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"
import { defineConfig } from "vite"

const here = import.meta.dirname
// 網頁版只允許自己的程式與 Firebase 登入需要的網域（Python 由同源 Worker 載入）
const CSP = [
  "default-src 'self'", "script-src 'self' https://apis.google.com", "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob: https://*.googleusercontent.com",
  "font-src 'self' data:", "connect-src 'self' https://*.googleapis.com", "frame-src https://thesis-studio-tw.firebaseapp.com", "worker-src 'self'", "object-src 'none'", "base-uri 'none'", "form-action 'self'",
].join("; ")
// mode=web：純靜態網頁版（GitHub Pages），Python 後端改在瀏覽器內執行
export default defineConfig(({ mode }) => {
  const web = mode === "web"
  const h = createHash("sha256")
  for (const f of ["app", "pyc-core", "pyc-stats", "pyc-cfa"]) {
    const p = path.join(here, `public/py/${f}.zip`)
    if (web && !existsSync(p)) throw new Error(`缺少 ${p}，請先執行 scripts/build_web.py 與 scripts/build_pyc.mjs`)
    if (web) h.update(readFileSync(p))
  }
  return {
    plugins: [react(), tailwindcss(), ...(web ? [{ name: "csp", transformIndexHtml: () => [{ tag: "meta", injectTo: "head-prepend" as const, attrs: { "http-equiv": "Content-Security-Policy", content: CSP } }] }] : [])],
    base: web ? process.env.BASE_PATH ?? "/thesis-studio/" : "/",
    publicDir: web ? "public" : false,
    define: { __PY_HASH__: JSON.stringify(h.digest("hex").slice(0, 12)) },
    resolve: { alias: { "@": path.resolve(here, "src") } },
    server: { host: "127.0.0.1", port: 5173, proxy: { "/api": "http://127.0.0.1:8321" } },
    worker: { format: "es" as const },
    build: { chunkSizeWarningLimit: 900, outDir: web ? "dist-web" : "dist" },
  }
})
