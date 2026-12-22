// 端對端加密（與教檢網相同做法）：資料金鑰隨機產生，用密碼與備援碼各包一份；雲端只存亂碼
export interface Wrapped { s: string; i: string; c: string }
export interface Keys { pw?: Wrapped; dp?: Wrapped; rc?: Wrapped }
type Bytes = Uint8Array<ArrayBuffer>
const TE = new TextEncoder(), TD = new TextDecoder()

export const b64 = (u: Uint8Array) => { let s = ""; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000)); return btoa(s) }
export const unb64 = (s: string): Bytes => Uint8Array.from(atob(s), (c) => c.charCodeAt(0))
const random = (n: number): Bytes => crypto.getRandomValues(new Uint8Array(n))

async function kek(secret: string, salt: Bytes) {
  const base = await crypto.subtle.importKey("raw", TE.encode(secret), "PBKDF2", false, ["deriveKey"])
  return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: 600_000, hash: "SHA-256" }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"])
}
export async function wrap(raw: Bytes, secret: string): Promise<Wrapped> {
  const salt = random(16), iv = random(12)
  return { s: b64(salt), i: b64(iv), c: b64(new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await kek(secret, salt), raw))) }
}
export async function unwrap(w: Wrapped, secret: string): Promise<Bytes> {
  return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(w.i) }, await kek(secret, unb64(w.s)), unb64(w.c)))
}
export const newDataKey = () => random(32)
export const importKey = (raw: Bytes) => crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"])

/** context 綁定用途（專案代號＋版次），密文被搬到別處就解不開 */
export async function seal(key: CryptoKey, data: Bytes, context: string): Promise<Bytes> {
  const iv = random(12)
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: TE.encode(context) }, key, data))
  const out = new Uint8Array(12 + ct.length)
  out.set(iv); out.set(ct, 12)
  return out
}
export async function open(key: CryptoKey, data: Bytes, context: string): Promise<Bytes> {
  return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: data.slice(0, 12), additionalData: TE.encode(context) }, key, data.slice(12)))
}
export const text = (s: string): Bytes => TE.encode(s)
export const untext = (u: Bytes) => TD.decode(u)

const ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
const group = (s: string) => s.replace(/(.{4})(?=.)/g, "$1-")
export const newRecovery = () => group([...random(20)].map((x) => ALPHA[x % 32]).join(""))
export const normRecovery = (s: string) => group(s.toUpperCase().replace(/[^A-Z2-9]/g, ""))
