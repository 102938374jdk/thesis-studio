// 帳號與雲端同步：每個專案打包 → 本機加密 → 切成小塊存進 Firestore
import { initializeApp } from "firebase/app"
import {
  browserLocalPersistence, createUserWithEmailAndPassword, deleteUser, EmailAuthProvider, getAuth, GoogleAuthProvider, onAuthStateChanged,
  reauthenticateWithCredential, reauthenticateWithPopup, sendPasswordResetEmail, setPersistence, signInWithEmailAndPassword, signInWithPopup, signOut, type User,
} from "firebase/auth"
import {
  Bytes, collection, deleteDoc, doc, getDoc, getDocs, getFirestore, runTransaction, serverTimestamp, setDoc,
} from "firebase/firestore/lite"
import { useSyncExternalStore } from "react"
import { onWrite, py } from "./client"
import { b64, importKey, type Keys, newDataKey, newRecovery, normRecovery, open, seal, text, unb64, untext, unwrap, wrap } from "./crypto"
import { firebaseConfig } from "./firebaseConfig"

const PART = 900_000, MAX_PARTS = 40
interface Local { slug: string; name: string; archived: boolean; cid: string | null; rev: number; sha: string | null }
interface Head { rev: number; bid: string; n: number; gone: boolean; meta: Bytes }

type State = {
  user: User | null; status: "off" | "locked" | "syncing" | "ok" | "error"; at: string; message: string
  need: null | "create" | "unlock"; recovery: string | null; version: number
}
let state: State = { user: null, status: "off", at: "", message: "", need: null, recovery: null, version: 0 }
const subs = new Set<() => void>()
const set = (p: Partial<State>) => { state = { ...state, ...p }; subs.forEach((f) => f()) }
export const useCloud = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f) }, () => state)

const app = initializeApp(firebaseConfig!)
const auth = getAuth(app), db = getFirestore(app)
let key: CryptoKey | null = null, raw: Uint8Array<ArrayBuffer> | null = null, keys: Keys = {}, loginPw = ""

const userDoc = () => doc(db, "users", state.user!.uid)
const projects = () => collection(userDoc(), "projects")
const cacheName = (uid: string) => `thesis-dk-${uid}`
const usesPassword = (u: User) => u.providerData.some((p) => p.providerId === "password")

const MESSAGES: Record<string, string> = {
  "auth/invalid-credential": "email 或密碼不正確", "auth/wrong-password": "密碼不正確", "auth/user-not-found": "email 或密碼不正確",
  "auth/email-already-in-use": "這個 email 已經註冊，請直接登入", "auth/invalid-email": "email 格式不正確",
  "auth/weak-password": "密碼太短，至少 8 個字元", "auth/password-does-not-meet-requirements": "密碼至少 8 個字元",
  "auth/popup-closed-by-user": "登入視窗已關閉", "auth/cancelled-popup-request": "登入視窗已關閉", "auth/popup-blocked": "瀏覽器擋住了登入視窗，請允許彈出視窗後再試",
  "auth/too-many-requests": "嘗試太多次，請稍後再試", "auth/network-request-failed": "網路連線失敗",
  "auth/operation-not-allowed": "Google 登入還沒開放，請先用 email", "auth/unauthorized-domain": "這個網址還沒開放 Google 登入，請先用 email",
  "permission-denied": "雲端拒絕存取，請重新登入", "resource-exhausted": "今天的免費雲端額度已用完，資料仍存在這台裝置，明天會再同步", unavailable: "連不上雲端，資料仍存在這台裝置",
}
export const explain = (e: unknown) => { const c = (e as { code?: string }).code ?? ""; return MESSAGES[c] ?? MESSAGES[c.replace("firestore/", "")] ?? (e as Error).message ?? "發生錯誤" }

// ---- 登入 ----
export const google = () => { const p = new GoogleAuthProvider(); p.setCustomParameters({ prompt: "select_account" }); return signInWithPopup(auth, p) }
export const login = async (mail: string, pw: string) => { loginPw = pw; try { await signInWithEmailAndPassword(auth, mail, pw) } catch (e) { loginPw = ""; throw e } }
export const register = async (mail: string, pw: string) => { loginPw = pw; try { await createUserWithEmailAndPassword(auth, mail, pw) } catch (e) { loginPw = ""; throw e } }
export const resetPassword = (mail: string) => sendPasswordResetEmail(auth, mail)

export function init() {
  void setPersistence(auth, browserLocalPersistence)
  onWrite(() => schedule(20_000))
  addEventListener("online", () => schedule(500))
  document.addEventListener("visibilitychange", () => schedule(500))
  onAuthStateChanged(auth, (u) => void onUser(u).catch((e) => set({ status: "error", message: explain(e) })))
}

async function onUser(u: User | null) {
  key = raw = null; keys = {}
  if (!u && !state.user) return
  if (!u) { await py("use_home", ["guest"], true); set({ user: null, status: "off", need: null, message: "", version: state.version + 1 }); return }
  set({ user: u, status: "locked", message: "" })
  // 每個帳號在瀏覽器內有自己的資料夾；離線時也能先用
  await py("use_home", [u.uid.replace(/[^A-Za-z0-9]/g, "")], true)
  set({ version: state.version + 1 })
  await unlockAuto()
}

async function unlockAuto() {
  const u = state.user!
  const cached = localStorage.getItem(cacheName(u.uid))
  let snap
  try { snap = await getDoc(userDoc()) } catch (e) {
    if (cached) { raw = unb64(cached); key = await importKey(raw) }
    throw e
  }
  keys = (snap.data()?.wk as Keys | undefined) ?? {}
  if (!keys.rc) { // 新帳號
    if (usesPassword(u) && loginPw) return void (await create(loginPw))
    return set({ need: "create" })
  }
  if (cached && snap.data()?.probe) {
    try {
      const k = await importKey(unb64(cached))
      await open(k, unb64(snap.data()!.probe), "probe")
      raw = unb64(cached); key = k
      return void (await unlocked())
    } catch { /* 金鑰已更換，改問密碼 */ }
  }
  if (loginPw && keys.pw) {
    try { raw = await unwrap(keys.pw, loginPw); return void (await unlocked()) } catch { /* 登入密碼重設過 */ }
  }
  set({ need: "unlock" })
}

/** 建立資料金鑰。email 帳號直接用登入密碼；Google 帳號另設資料密碼 */
export async function create(secret: string) {
  const u = state.user!, rc = newRecovery()
  raw = newDataKey()
  const w = await wrap(raw, secret)
  keys = { rc: await wrap(raw, rc), ...(usesPassword(u) ? { pw: w } : { dp: w }) }
  await setDoc(userDoc(), { wk: keys, probe: b64(await seal(await importKey(raw), text("ok"), "probe")), updatedAt: serverTimestamp() })
  set({ need: null, recovery: rc })
  await unlocked()
}

export async function unlock(secret: string) {
  for (const [w, s] of [[keys.dp, secret], [keys.pw, secret], [keys.rc, normRecovery(secret)]] as const) {
    if (!w) continue
    try { raw = await unwrap(w, s) } catch { continue }
    if (loginPw && usesPassword(state.user!)) await saveKeys({ ...keys, pw: await wrap(raw, loginPw) })
    return unlocked()
  }
  throw new Error("密碼或備援碼不正確")
}
async function saveKeys(k: Keys) { keys = k; await setDoc(userDoc(), { wk: keys, updatedAt: serverTimestamp() }, { merge: true }) }

async function unlocked() {
  key = await importKey(raw!); loginPw = ""
  localStorage.setItem(cacheName(state.user!.uid), b64(raw!))
  const n = await py<number>("adopt_guest", [], true)
  set({ need: null, version: state.version + (n ? 1 : 0) })
  await sync()
}
export const closeRecovery = () => set({ recovery: null })
export async function renewRecovery() {
  const rc = newRecovery()
  await saveKeys({ ...keys, rc: await wrap(raw!, rc) })
  set({ recovery: rc })
}

/** wipe：清掉這台裝置上的資料（公用電腦）。呼叫端須先確認已同步 */
export async function logout(wipe: boolean) {
  const uid = state.user!.uid
  clearTimeout(timer)
  await running
  localStorage.removeItem(cacheName(uid))
  if (wipe) await py("wipe_home", [], true)
  await signOut(auth)
}

export async function deleteAccount(password: string) {
  const u = state.user!
  if (usesPassword(u)) await reauthenticateWithCredential(u, EmailAuthProvider.credential(u.email!, password))
  else await reauthenticateWithPopup(u, new GoogleAuthProvider())
  clearTimeout(timer)
  await running
  key = null
  for (const d of (await getDocs(projects())).docs) await removeCloud(d.id)
  await deleteDoc(userDoc())
  localStorage.removeItem(cacheName(u.uid))
  await py("release_to_guest", [], true)
  await deleteUser(u)
}
const partsOf = (cid: string) => collection(doc(projects(), cid), "parts")
async function removeCloud(cid: string) {
  for (const p of (await getDocs(partsOf(cid))).docs) await deleteDoc(p.ref)
  await deleteDoc(doc(projects(), cid))
}

// ---- 同步 ----
let timer: ReturnType<typeof setTimeout> | undefined, running: Promise<void> = Promise.resolve(), busy = false, again = false
export function schedule(ms: number) {
  if (!key) return
  clearTimeout(timer)
  timer = setTimeout(() => void sync(), ms)
}
export function sync(): Promise<void> {
  if (!key) return Promise.resolve()
  if (busy) { again = true; return running }
  busy = true; clearTimeout(timer)
  set({ status: "syncing", message: "" })
  running = run().then(
    (note) => set({ status: "ok", at: new Date().toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false }), message: note }),
    (e) => { console.warn(e); set({ status: "error", message: explain(e) }); timer = setTimeout(() => void sync(), 5 * 60_000) },
  ).finally(() => { busy = false; if (again) { again = false; schedule(1000) } })
  return running
}

const id = (n: number) => [...crypto.getRandomValues(new Uint8Array(n))].map((x) => (x % 36).toString(36)).join("")
/** 正在開啟的專案不在背後替換內容，回首頁時再更新 */
const openSlug = () => decodeURIComponent(/\/p\/([^/]+)/.exec(location.pathname)?.[1] ?? "")

async function run(): Promise<string> {
  const heads = new Map<string, Head>((await getDocs(projects())).docs.map((d) => [d.id, d.data() as Head]))
  const local = await py<Local[]>("sync_list")
  const notes: string[] = []
  let changed = false
  for (const p of local) {
    const h = p.cid ? heads.get(p.cid) : undefined
    if (p.archived) {
      if (h && !h.gone && h.rev === p.rev) { await setGone(p, h) }
      else if (h && !h.gone) await py("sync_mark", [p.slug, true, null, 0, null], true) // 別台裝置之後又改過：保留雲端那份
      if (h) heads.delete(h.gone || h.rev === p.rev ? p.cid! : "")
      continue
    }
    if (p.cid) heads.delete(p.cid)
    if (p.cid && !h) { // 已在別台裝置永久刪除；這台先封存，不直接消失
      await py("sync_mark", [p.slug, false, null, 0, null], true)
      if (openSlug() !== p.slug) { await py("sync_archive", [p.slug], true); changed = true }
      continue
    }
    const [sha, data] = await py<[string, Uint8Array<ArrayBuffer> | null]>("sync_export", [p.slug, h?.gone && h.rev === p.rev ? null : p.sha]) // 剛從封存復原：一定重傳
    if (h && h.rev > p.rev) {
      if (openSlug() === p.slug) { notes.push(`「${p.name}」在其他裝置有新內容，回到首頁後會自動更新`); continue }
      if (data) { // 兩邊都改過，兩份都留
        await py("sync_fork", [p.slug], true)
        notes.push(`「${p.name}」兩台裝置都改過，已把這台的版本另存一份`)
        again = true
      }
      if (h.gone) { // 別台裝置封存了；記下版次，之後在這台復原才會重新上傳
        await py("sync_mark", [p.slug, false, p.cid, h.rev, sha], true)
        await py("sync_archive", [p.slug], true)
      }
      else await pull(p.cid!, h, p.slug, sha)
      changed = true
    } else if (data) {
      if (data.length > PART * MAX_PARTS - 1000) { notes.push(`「${p.name}」超過 36 MB，只存在這台裝置`); continue }
      await push(p, sha, data, h)
    }
  }
  for (const [cid, h] of heads) if (cid && !h.gone) { await pull(cid, h, null, null); changed = true }
  if (changed) set({ version: state.version + 1 })
  return notes.join("；")
}

async function push(p: Local, sha: string, data: Uint8Array<ArrayBuffer>, h?: Head) {
  const cid = p.cid ?? id(20), bid = id(12), base = h?.rev ?? 0
  const sealed = await seal(key!, data, `${cid}:${bid}`), n = Math.ceil(sealed.length / PART)
  const parts = partsOf(cid)
  for (let i = 0; i < n; i++) await setDoc(doc(parts, `${bid}_${i}`), { d: Bytes.fromUint8Array(sealed.subarray(i * PART, (i + 1) * PART)) })
  const meta = Bytes.fromUint8Array(await seal(key!, text(JSON.stringify({ name: p.name })), `${cid}:meta`))
  const ref = doc(projects(), cid)
  const won = await runTransaction(db, async (t) => {
    const now = (await t.get(ref)).data() as Head | undefined
    if ((now?.rev ?? 0) !== base) return false
    t.set(ref, { rev: base + 1, bid, n, gone: false, meta, updatedAt: serverTimestamp() })
    return true
  })
  if (!won) { // 別台裝置剛好先存了：丟掉這次上傳，下一輪走衝突流程
    for (let i = 0; i < n; i++) await deleteDoc(doc(parts, `${bid}_${i}`))
    again = true
    return
  }
  await py("sync_mark", [p.slug, false, cid, base + 1, sha], true)
  if (h) for (let i = 0; i < h.n; i++) await deleteDoc(doc(parts, `${h.bid}_${i}`))
}

async function setGone(p: Local, h: Head) {
  const ref = doc(projects(), p.cid!)
  await runTransaction(db, async (t) => {
    const now = (await t.get(ref)).data() as Head | undefined
    if (now?.rev === h.rev) t.set(ref, { ...now, rev: h.rev + 1, gone: true, updatedAt: serverTimestamp() })
  })
  await py("sync_mark", [p.slug, true, p.cid, h.rev + 1, p.sha], true)
}

async function pull(cid: string, h: Head, slug: string | null, sha: string | null) {
  const chunks: Uint8Array[] = []
  for (let i = 0; i < h.n; i++) {
    const d = await getDoc(doc(partsOf(cid), `${h.bid}_${i}`))
    if (!d.exists()) { again = true; throw new Error("雲端內容正在更新，稍後會自動再試") }
    chunks.push((d.data().d as Bytes).toUint8Array())
  }
  const all = new Uint8Array(chunks.reduce((a, c) => a + c.length, 0))
  let o = 0
  for (const c of chunks) { all.set(c, o); o += c.length }
  const { name } = JSON.parse(untext(await open(key!, new Uint8Array(h.meta.toUint8Array()), `${cid}:meta`)))
  await py("sync_pull", [await open(key!, all, `${cid}:${h.bid}`), slug, sha, name, cid, h.rev], true)
}

/** 永久刪除封存專案前，先刪掉雲端那份 */
export async function purge(archivedId: string) {
  const cid = (await py<Local[]>("sync_list")).find((p) => p.archived && p.slug === archivedId)?.cid
  if (!cid || !state.user) return
  if (!key) throw new Error("請先解鎖雲端資料再刪除")
  await running
  await removeCloud(cid)
}
/** 沒有未完成或被略過（過大、開啟中）的項目，才能清除本機資料 */
export const isSynced = () => state.status === "ok" && !state.message && !again
