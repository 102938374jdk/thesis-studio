import type { ComponentProps } from "react"
import { Select } from "@/components/ui"
import { ROUTES } from "./routes"

export const TypeSelect = (p: ComponentProps<typeof Select>) => (
  <Select {...p}>{ROUTES.map((g) => <optgroup key={g.group} label={g.group}>{g.items.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</optgroup>)}</Select>
)
