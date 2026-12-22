// 預先編譯瀏覽器版會用到的 Python 模組（輸出 frontend/public/py/pyc.zip），把首次載入時間壓低。
// 用法：node scripts/build_pyc.mjs [快取資料夾]；--test <pytest 參數…> 則改為在 Pyodide 內跑後端測試。
import fs from "node:fs"
import path from "node:path"
import { createRequire } from "node:module"
import { pathToFileURL } from "node:url"
const root = path.resolve(import.meta.dirname, ".."), out = path.join(root, "frontend/public/py")
const require = createRequire(path.join(root, "frontend/package.json"))
const { loadPyodide } = await import(pathToFileURL(require.resolve("pyodide/pyodide.mjs")))
const rt = JSON.parse(fs.readFileSync(path.join(root, "frontend/src/web/runtime.json"), "utf8"))
const t0 = Date.now(), log = (m) => console.log(`${((Date.now() - t0) / 1000).toFixed(1)}s ${m}`)
const test = process.argv.indexOf("--test")
const cache = path.join(root, "frontend/node_modules/.cache/pyodide"); fs.mkdirSync(cache, { recursive: true })
const py = await loadPyodide({ packageCacheDir: cache, packageBaseUrl: `https://cdn.jsdelivr.net/pyodide/v${rt.version}/full/` })
const load = (list) => py.loadPackage(list, { messageCallback() {} })
const unzip = (f) => py.unpackArchive(new Uint8Array(fs.readFileSync(path.join(out, f))), "zip", { extractDir: "/" })
unzip("app.zip")
if (test > 0) {
  await load([...rt.core, ...rt.stats, ...rt.cfa, "httpx", "pytest"])
  for (const f of ["core", "stats", "cfa"]) unzip(`pyc-${f}.zip`)
  py.globals.set("ARGS", py.toPy(process.argv.slice(test + 1)))
  const code = await py.runPythonAsync(`
import os, sys, pytest
sys.path[:0] = ["/thesis/backend", "/thesis/site"]
os.chdir("/thesis/backend")
int(pytest.main(["-q", "-p", "no:warnings", "-p", "no:cacheprovider", "--tb=short", *ARGS]))`)
  log("測試"); process.exit(code)
}
await py.runPythonAsync(`
import sys, warnings, importlib, importlib.util, marshal, zipfile
warnings.simplefilter("ignore")
sys.path[:0] = ["/thesis/backend", "/thesis/site"]
done = set()
def pack(name):
    n = 0
    with zipfile.ZipFile(f"/{name}.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted({getattr(m, "__file__", None) or "" for m in list(sys.modules.values())} - done):
            if not f.endswith(".py") or not f.startswith(("/lib/python3.14/site-packages/", "/thesis/")):
                continue
            done.add(f)
            src = open(f, "rb").read()
            # 不檢查原始碼時間的 pyc（PEP 552）；版本由同一次建置固定
            z.writestr(importlib.util.cache_from_source(f).lstrip("/"), importlib.util.MAGIC_NUMBER + (1).to_bytes(4, "little")
                       + importlib.util.source_hash(src) + marshal.dumps(compile(src, f, "exec", dont_inherit=True)))
            n += 1
    return n`)
// 分三段載入：核心（寫作、文獻）→ 統計 → CFA；延後匯入的模組也一起編譯
const phases = {
  core: `from app import web
app = web._get_app()
import jieba, bibtexparser, rispy, pypdf, docx`,
  stats: `web.load_stats()
import openpyxl, xlrd, app.services.demo, sklearn.feature_extraction.text, statsmodels.multivariate.factor_rotation`,
  cfa: "import semopy",
}
for (const [name, code] of Object.entries(phases)) {
  await load(rt[name])
  const t = Date.now(); await py.runPythonAsync(code)
  const n = await py.runPythonAsync(`pack("pyc-${name}")`), f = path.join(out, `pyc-${name}.zip`)
  fs.writeFileSync(f, py.FS.readFile(`/pyc-${name}.zip`))
  log(`${name}：匯入 ${Math.round((Date.now() - t) / 1000)}s，${n} 個模組，${(fs.statSync(f).size / 1e6).toFixed(1)} MB`)
}
process.exit(0)
