import { useState } from "react"
import { useSearchParams } from "react-router-dom"
import { Load, Page } from "@/components/shared"
import { Tabs } from "@/components/ui"
import { Datasets } from "@/components/quant/Datasets"
import { Results } from "@/components/quant/Results"
import { Runner } from "@/components/quant/Runner"
import type { Dataset } from "@/components/quant/common"
import { useGet } from "@/lib/api"

export default function Quant() {
  const q = useGet<Dataset[]>("/datasets")
  const [sp] = useSearchParams()
  const ask = sp.get("ask") ?? undefined
  const [tab, setTab] = useState(ask ? "run" : "data")
  const [datasetId, setDatasetId] = useState<number>()
  const [analysisId, setAnalysisId] = useState<number>()
  return (
    <Page title="量化分析" sub="上傳資料、執行統計分析，取得 APA 格式的表格與文字敘述。">
      <Load q={q}>{(datasets) => {
        const selected = datasets.find((d) => d.id === datasetId) ?? datasets[0]
        return (
          <Tabs value={tab} onValueChange={setTab} tabs={[
            { value: "data", label: "資料集", content: <Datasets datasets={datasets} selected={selected} onSelect={setDatasetId} /> },
            { value: "run", label: "執行分析", content: <Runner ask={ask} datasets={datasets} selected={selected} onSelect={setDatasetId} onDone={(a) => { setAnalysisId(a.id); setTab("results") }} /> },
            { value: "results", label: "結果", content: <Results selected={analysisId} onSelect={setAnalysisId} /> },
          ]} />
        )
      }}</Load>
    </Page>
  )
}
