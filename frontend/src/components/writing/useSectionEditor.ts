import type { Node as PMNode } from "@tiptap/pm/model"
import { useEditor, type Editor } from "@tiptap/react"
import { useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import { FORCE, activeBlock, assignIds, extensions, replaceDoc } from "@/components/editor"
import { request, useProject } from "@/lib/api"
import { toBlock, toBlocks, toDoc } from "@/lib/blocks"
import type { Section } from "@/lib/types"

export type SaveState = "saved" | "dirty" | "saving" | "error"
export const SAVE_LABEL: Record<SaveState, string> = { saved: "已存檔", dirty: "編輯中", saving: "存檔中", error: "存檔失敗" }

const emptyNode = (n: PMNode) => toBlock(n.toJSON()) === null
const snapshot = (e: Editor) => JSON.stringify(toBlocks(e.getJSON() as never))
export const countChars = (e: Editor) => toBlocks(e.getJSON() as never).reduce((a, b) => a + b.text.length, 0)

// 離開畫面時仍在存的內容；重新讀取章節前要先等它存完，否則會讀到舊稿
let leaving: Promise<unknown> = Promise.resolve()
export const settled = () => leaving

/** 單一小節的編輯器：載入、自動存檔、鎖定段落 */
export function useSectionEditor(initial: Section, onKey?: (e: Editor, dir: "up" | "down") => boolean) {
  const { base, slug } = useProject()
  const qc = useQueryClient()
  const [state, setState] = useState<SaveState>("saved")
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const chain = useRef<Promise<void>>(Promise.resolve())
  const last = useRef(JSON.stringify(toBlocks(toDoc(initial.blocks))))
  const keyRef = useRef(onKey)
  keyRef.current = onKey

  const editor: Editor = useEditor({
    extensions, content: toDoc(initial.blocks), immediatelyRender: true,
    editorProps: {
      attributes: { "aria-label": `${initial.title} 正文`, spellcheck: "false" },
      handleKeyDown: (view, e) => {
        if (!keyRef.current || e.isComposing || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey || !view.state.selection.empty) return false
        const { $head } = view.state.selection, doc = view.state.doc
        if (e.key === "ArrowDown" && $head.index(0) === doc.childCount - 1 && view.endOfTextblock("down")) return keyRef.current(editor, "down")
        if (e.key === "ArrowUp" && $head.index(0) === 0 && view.endOfTextblock("up")) return keyRef.current(editor, "up")
        return false
      },
    },
    onUpdate: () => { setState("dirty"); clearTimeout(timer.current); timer.current = setTimeout(() => void flush().catch(() => {}), 1200) },
  })

  /** 依序存檔；回傳時保證目前內容已在伺服器 */
  const flush = useCallback((): Promise<void> => {
    clearTimeout(timer.current)
    const job = chain.current.catch(() => {}).then(async () => {
      const key = snapshot(editor)
      if (key === last.current) { setState("saved"); return }
      setState("saving")
      try {
        const s = await request<Section>("PUT", `${base}/sections/${initial.id}/blocks`, { blocks: JSON.parse(key) })
        for (const k of ["/outline", "/health", "/graph", "/citations/report"]) qc.invalidateQueries({ queryKey: [slug, k] })
        if (editor.isDestroyed) return
        if (snapshot(editor) === key) {
          assignIds(editor, s.blocks, emptyNode)
          last.current = snapshot(editor)
          setState("saved")
        } else setState("dirty")
      } catch (e) { setState("error"); toast.error(`尚未存檔：${(e as Error).message}`); throw e }
    })
    chain.current = job
    return job
  }, [editor, base, slug, initial.id, qc])

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (state !== "saved") e.preventDefault() }
    addEventListener("beforeunload", warn)
    return () => removeEventListener("beforeunload", warn)
  }, [state])
  const flushRef = useRef(flush)
  flushRef.current = flush
  useEffect(() => () => { if (timer.current) leaving = Promise.allSettled([leaving, flushRef.current()]) }, [])

  const load = useCallback((s: Section) => {
    replaceDoc(editor, toDoc(s.blocks))
    last.current = snapshot(editor)
    setState("saved")
  }, [editor])

  const toggleLock = async () => {
    try {
      await flush()
      const b = activeBlock(editor)
      if (!b?.id) return toast.error("空白段落不能鎖定")
      await request("PATCH", `${base}/blocks/${b.id}/lock`, { locked: !b.locked })
      let pos = -1
      editor.state.doc.forEach((n, p) => { if (n.attrs.blockId === b.id) pos = p })
      if (pos >= 0) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...editor.state.doc.nodeAt(pos)!.attrs, locked: !b.locked }).setMeta(FORCE, true).setMeta("addToHistory", false).setMeta("preventUpdate", true))
      qc.invalidateQueries({ queryKey: [slug, "/outline"] })
    } catch (e) { toast.error((e as Error).message) }
  }

  return { editor, state, flush, load, toggleLock }
}
