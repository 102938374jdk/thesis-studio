import { describe, expect, it } from "vitest"
import { citeLabel, makeToken, parseToken, toBlocks, toDoc } from "./blocks"
import type { Block, Source } from "./types"

const b = (type: Block["type"], text: string, id = 1): Block => ({ id, type, text, analysis_id: null, locked: 0, origin: "human" })

describe("段落轉換", () => {
  it.each([
    ["paragraph", "研究指出[@S1;@S2:p.5]，**顯著**且 *p* < .05。"],
    ["paragraph", "[@S3|n]認為\n換行"],
    ["heading", "壹、理論"],
    ["quote", "第一行\n第二行"],
    ["list", "- 甲[@S1]\n- 乙"],
  ] as const)("%s 來回不失真", (type, text) => {
    expect(toBlocks(toDoc([b(type, text)]))).toEqual([{ id: 1, type, text, analysis_id: null }])
  })
  it("空白段落不存檔、分析表保留 id", () => {
    expect(toBlocks(toDoc([b("paragraph", " ")]))).toEqual([])
    expect(toBlocks(toDoc([{ ...b("analysis", ""), analysis_id: 9 }]))).toEqual([{ id: 1, type: "analysis", text: "", analysis_id: 9 }])
  })
  it("孤立星號不當成標記", () => {
    expect(toBlocks(toDoc([b("paragraph", "2 * 3 = 6")]))[0].text).toBe("2 * 3 = 6")
  })
})

describe("引用 token", () => {
  it("解析與重組互逆", () => {
    const { items, narrative } = parseToken("[@S1;@S2:p.5|n]")
    expect(makeToken(items, narrative)).toBe("[@S1;@S2:p.5|n]")
  })
  it("庫中沒有的來源要標示", () => {
    const src = new Map([[1, { in_text: "（Skaalvik & Skaalvik, 2010）" } as Source]])
    expect(citeLabel("[@S1|n]", src)).toEqual({ label: "Skaalvik 與 Skaalvik（2010）", bad: false })
    expect(citeLabel("[@S9]", src).bad).toBe(true)
  })
})
