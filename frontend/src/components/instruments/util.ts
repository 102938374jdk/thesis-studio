export interface Item { id: number; position: number; dimension: string; text: string; reversed: boolean; probes: string[] }
export interface Dimension { name: string; definition: string }
export interface Spec { points?: number; labels?: string[]; dimensions?: Dimension[]; topic?: string; population?: string; questions?: string[] | string }
export interface Instrument { id: number; name: string; kind: "scale" | "interview"; spec: Spec; items: Item[] }
export const PHASES = ["開場", "核心", "追問", "結尾"]
export const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean)
