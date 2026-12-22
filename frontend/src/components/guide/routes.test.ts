import { readFileSync } from "node:fs"
import { expect, test } from "vitest"
import { QUESTIONS } from "../quant/questions"
import { ALL, stepsOf } from "./routes"

const read = (p: string) => readFileSync(p, "utf8")

test("研究類型和後端的章節安排一致", () => {
  const ids = [...read("../backend/app/core/projects.py").split("OUTLINES:")[1].split("\n}")[0].matchAll(/^ {4}"(\w+)":/gm)].map((m) => m[1])
  expect(ALL.map((r) => r.id).sort()).toEqual(ids.sort())
})

test("每個步驟的連結都到得了", () => {
  const kinds = new Set(QUESTIONS.flatMap((g) => g.items.map((i) => i.kind)))
  const app = read("src/App.tsx"), qual = read("src/pages/Qual.tsx"), tools = read("src/pages/Instruments.tsx")
  for (const r of ALL) for (const s of stepsOf(r).flatMap((g) => g.items)) for (const [label, to] of s.to ?? []) {
    const [page, query] = to.split("?"), v = query?.split("=")[1]
    expect(app, `${r.id} ${label}`).toContain(`${page}: lazy(`)
    if (page === "quant" && v) expect(kinds.has(v), `${r.id} ${label} ${v}`).toBe(true)
    if (page === "qual" && v) expect(qual, `${label} ${v}`).toContain(`value: "${v}"`)
    if (page === "instruments" && v) expect(tools).toContain(`value: "${v}"`)
  }
})
