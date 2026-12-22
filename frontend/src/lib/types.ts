export interface Project {
  slug: string; name: string; description: string; created_at: string; updated_at: string; characters: number
  counts: { sources: number; datasets: number; transcripts: number; analyses: number }
}
export interface Author { family?: string; given?: string; literal?: string }
export interface Source {
  id: number; type: string; title: string; authors: Author[]; year: string; container: string; volume: string; issue: string
  pages: string; publisher: string; doi: string; url: string; lang: "zh" | "en"; abstract: string; keywords: string[]
  file_name: string; method: string; population: string; sample_size: number | null; findings: string; direction: string
  notes: string; verified: number; variables: { name: string; role: string }[]
  reference: string; in_text: string; missing_fields: string[]
}
export interface Block {
  id: number | null; type: "paragraph" | "heading" | "quote" | "list" | "analysis"; text: string
  analysis_id: number | null; locked: number; origin: string
}
export interface SectionSettings {
  research_questions: string; operational_definitions: string; source_ids: number[]; extra_arguments: string; instruction: string
}
export interface Section {
  id: number; number: number; title: string; chapter_id: number; chapter_number: number; chapter_title: string
  settings: SectionSettings; blocks: Block[]
}
export interface Chapter {
  id: number; number: number; title: string; target_words: number
  sections: { id: number; number: number; title: string; chars: number; blocks: number; locked: number }[]
}
export interface GroundingReport {
  ok: boolean; cited_ids: number[]; unknown_ids: number[]; outside_ids: number[]; unmatched_manual: string[]
  uncited_claims: string[]; unsupported_numbers: string[]
}
export interface Revision {
  id: number; section_id: number; block_id: number | null; instruction: string; before_text: string; after_text: string
  provider: string; report: GroundingReport; status: string; created_at: string
}
export interface Analysis {
  id: number; dataset_id: number | null; kind: string; title: string; params: Record<string, unknown>; result: AnalysisResult; created_at: string
  plain?: { answer: string; points: string[]; next: string } | null
}
export interface ResultTable {
  title: string; columns: { key: string; label: string; align?: string; italic?: boolean }[]; rows: Record<string, unknown>[]; note?: string
}
export interface AnalysisResult {
  tables: ResultTable[]; figures: Record<string, any>[]; text: string; stats: Record<string, unknown>
  checks: { name: string; status: "pass" | "warn" | "fail"; detail: string; suggestion?: string; alternative?: { kind: string; label: string; params: Record<string, unknown> } | null }[]
}
