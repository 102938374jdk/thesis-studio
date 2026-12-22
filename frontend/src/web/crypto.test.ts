import { expect, test } from "vitest"
import { b64, importKey, newDataKey, newRecovery, normRecovery, open, seal, text, unb64, untext, unwrap, wrap } from "./crypto"

test("密碼與備援碼都能解開同一把金鑰，錯的不行", async () => {
  const raw = newDataKey(), rc = newRecovery()
  const a = await wrap(raw, "my data password"), b = await wrap(raw, rc)
  expect(b64(await unwrap(a, "my data password"))).toBe(b64(raw))
  expect(b64(await unwrap(b, normRecovery(rc.toLowerCase().replaceAll("-", " "))))).toBe(b64(raw))
  await expect(unwrap(a, "wrong")).rejects.toThrow()
})

test("密文綁定用途，內容不外露", async () => {
  const key = await importKey(newDataKey()), c = await seal(key, text("論文內容"), "p1:1")
  expect(untext(await open(key, c, "p1:1"))).toBe("論文內容")
  await expect(open(key, c, "p2:1")).rejects.toThrow()
  expect(b64(unb64(b64(c)))).toBe(b64(c))
})
