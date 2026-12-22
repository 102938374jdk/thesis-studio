import { readFileSync } from "node:fs"
import { expect, test } from "vitest"
import { QUESTIONS } from "./questions"

const items = QUESTIONS.flatMap((g) => g.items)

test("每個問題都對應到後端存在的方法與參數", () => {
  const src = ["descriptive", "compare", "models", "cfa", "sem", "cluster", "power", "design", "survey", "lab", "evidence"].map((f) => readFileSync(`../backend/app/stats/${f}.py`, "utf8")).join("\n")
  for (const i of items) {
    expect(src, i.kind).toContain(`@register("${i.kind}"`)
    for (const p of Object.keys(i.ask)) expect(src, `${i.kind}.${p}`).toContain(`par("${p}"`)
  }
  expect(new Set(items.map((i) => i.q)).size).toBe(items.length)
})

test("問題文字不出現統計術語", () => {
  for (const i of items) expect(`${i.q}${i.eg}`).not.toMatch(/檢定|變異數|迴歸|變項|顯著|信度|效度|因素分析|中介|調節|常態/)
})
