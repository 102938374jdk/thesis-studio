import { useQuery } from "@tanstack/react-query"
import {
  Activity, ArrowLeftRight, BookOpen, ChartColumn, ClipboardList, FileOutput, GitBranch, House, ListChecks, MessagesSquare, Network, PenLine, Radar, Settings2, Speech,
} from "lucide-react"
import { lazy, Suspense } from "react"
import { Link, NavLink, Navigate, Outlet, Route, Routes, useNavigate, useParams } from "react-router-dom"
import { request } from "@/lib/api"
import type { Project } from "@/lib/types"
import { cn } from "@/lib/utils"
import { AccountButton } from "@/web/WebRoot"

const Home = lazy(() => import("./pages/Home"))
const pages = {
  guide: lazy(() => import("./pages/Guide")),
  health: lazy(() => import("./pages/Health")), library: lazy(() => import("./pages/Library")), writing: lazy(() => import("./pages/Writing")),
  quant: lazy(() => import("./pages/Quant")), qual: lazy(() => import("./pages/Qual")), instruments: lazy(() => import("./pages/Instruments")),
  gaps: lazy(() => import("./pages/Gaps")), graph: lazy(() => import("./pages/Graph")), reviews: lazy(() => import("./pages/Reviews")),
  mixed: lazy(() => import("./pages/Mixed")), citations: lazy(() => import("./pages/Citations")), versions: lazy(() => import("./pages/Versions")),
  settings: lazy(() => import("./pages/Settings")),
}
type Key = keyof typeof pages
const nav: { group: string; items: [Key, string, typeof House][] }[] = [
  { group: "", items: [["guide", "研究步驟", ListChecks], ["health", "進度與健康度", Activity]] },
  { group: "文獻", items: [["library", "文獻庫", BookOpen], ["gaps", "缺口雷達", Radar], ["graph", "知識圖譜", Network]] },
  { group: "研究", items: [["instruments", "研究工具與表格", ClipboardList], ["quant", "量化分析", ChartColumn], ["qual", "質性分析", Speech], ["mixed", "混合方法", ArrowLeftRight]] },
  { group: "論文", items: [["writing", "寫作", PenLine], ["reviews", "口試模擬", MessagesSquare], ["citations", "引用檢查與匯出", FileOutput], ["versions", "版本", GitBranch]] },
]

function Shell() {
  const { slug } = useParams()
  const go = useNavigate()
  const { data } = useQuery({ queryKey: ["projects"], queryFn: () => request<Project[]>("GET", "/projects") })
  if (data && !data.some((p) => p.slug === slug)) return <Navigate to="/" replace />
  const link = ({ isActive }: { isActive: boolean }) =>
    cn("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 whitespace-nowrap text-white/80 hover:bg-white/10 hover:text-white [&_svg]:size-4 [&_svg]:shrink-0", isActive && "bg-white/16 font-medium text-white")
  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col bg-brand text-white md:sticky md:top-0 md:h-dvh md:w-56 md:overflow-y-auto">
        <div className="flex items-center gap-2 p-3 md:block md:space-y-2">
          <Link to="/" className="flex items-center gap-2 px-1 text-[13px] text-white/75 hover:text-white"><House className="size-4" /><span className="max-md:sr-only">所有專案</span></Link>
          <select aria-label="切換專案" value={slug} onChange={(e) => go(`/p/${e.target.value}/health`)}
            className="w-full min-w-0 truncate rounded-md border border-white/25 bg-white/10 px-2 py-1.5 font-medium text-white [&_option]:text-ink">
            {data?.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </select>
        </div>
        <nav aria-label="專案功能" className="flex gap-1 overflow-x-auto px-3 pb-2 md:flex-1 md:flex-col md:gap-0 md:overflow-visible">
          {nav.map((g) => (
            <div key={g.group} className="flex gap-1 md:mb-3 md:block">
              {g.group && <p className="px-2.5 pb-1 text-xs text-white/55 max-md:hidden">{g.group}</p>}
              {g.items.map(([k, label, Icon]) => <NavLink key={k} to={`/p/${slug}/${k}`} className={link}><Icon />{label}</NavLink>)}
            </div>
          ))}
          <NavLink to={`/p/${slug}/settings`} className={(s) => cn(link(s), "md:mt-auto")}><Settings2 />設定</NavLink>
          <AccountButton dark />
        </nav>
      </aside>
      <main className="min-w-0 flex-1"><Suspense fallback={<p className="p-8 text-muted">載入中</p>}><Outlet key={slug} /></Suspense></main>
    </div>
  )
}

export default function App() {
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/p/:slug" element={<Shell />}>
          <Route index element={<Navigate to="health" replace />} />
          {(Object.keys(pages) as Key[]).map((k) => { const C = pages[k]; return <Route key={k} path={k} element={<C />} /> })}
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
