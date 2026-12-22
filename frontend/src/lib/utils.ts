import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export const cn = (...i: ClassValue[]) => twMerge(clsx(i))
export const nf = (n: number) => n.toLocaleString("zh-TW")
