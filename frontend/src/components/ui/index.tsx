/* shadcn/ui 風格元件（Radix＋Tailwind，原始碼直接放在專案內可改）。 */
import * as CheckboxP from "@radix-ui/react-checkbox"
import * as DialogP from "@radix-ui/react-dialog"
import * as SwitchP from "@radix-ui/react-switch"
import * as TabsP from "@radix-ui/react-tabs"
import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"
import { Check, LoaderCircle, X } from "lucide-react"
import { useId, type ComponentProps, type ReactNode } from "react"
import { cn } from "@/lib/utils"

const button = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-brand text-white hover:bg-brand/88",
        outline: "border border-line bg-surface hover:bg-sunken",
        ghost: "hover:bg-brand-soft",
        danger: "border border-mark/40 bg-surface text-mark hover:bg-mark-soft",
      },
      size: { default: "h-9 px-3.5", sm: "h-7.5 px-2.5 text-[13px]", icon: "size-8" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
)
export function Button({ variant, size, className, asChild, loading, children, disabled, ...p }:
  ComponentProps<"button"> & VariantProps<typeof button> & { asChild?: boolean; loading?: boolean }) {
  if (asChild) return <Slot className={cn(button({ variant, size }), className)} {...p}>{children}</Slot>
  return (
    <button type="button" className={cn(button({ variant, size }), className)} disabled={disabled || loading} {...p}>
      {loading && <LoaderCircle className="animate-spin" />}{children}
    </button>
  )
}

const field = "w-full rounded-md border border-line bg-surface px-2.5 text-sm placeholder:text-muted/70 focus-visible:outline-2 focus-visible:outline-offset-0 disabled:opacity-60"
export const Input = ({ className, ...p }: ComponentProps<"input">) => <input className={cn(field, "h-9 file:mr-3 file:h-full file:border-0 file:border-r file:border-line file:bg-transparent file:pr-3 file:font-medium file:text-brand", className)} {...p} />
export const Textarea = ({ className, ...p }: ComponentProps<"textarea">) => <textarea className={cn(field, "min-h-20 py-2 leading-relaxed", className)} {...p} />
export const Select = ({ className, ...p }: ComponentProps<"select">) => <select className={cn(field, "h-9 pr-7", className)} {...p} />

/** 標籤＋控制項；children 是函式時會拿到 id 以連結 label */
export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode | ((id: string) => ReactNode); className?: string }) {
  const id = useId()
  const body = typeof children === "function" ? children(id) : children
  const Tag = typeof children === "function" ? "div" : "label"
  return (
    <Tag className={cn("block space-y-1", className)}>
      {typeof children === "function" ? <label htmlFor={id} className="block text-[13px] font-medium">{label}</label> : <span className="block text-[13px] font-medium">{label}</span>}
      {body}
      {hint && <span className="block text-xs text-muted">{hint}</span>}
    </Tag>
  )
}

export const Card = ({ className, ...p }: ComponentProps<"section">) => <section className={cn("rounded-lg border border-line bg-surface p-4", className)} {...p} />
export function CardTitle({ children, actions, sub }: { children: ReactNode; actions?: ReactNode; sub?: ReactNode }) {
  return (
    <header className="mb-3 flex flex-wrap items-start justify-between gap-2">
      <div><h2 className="text-[15px] font-semibold">{children}</h2>{sub && <p className="text-[13px] text-muted">{sub}</p>}</div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  )
}

const tones = { neutral: "bg-sunken text-muted border-line", brand: "bg-brand-soft text-brand border-transparent", ok: "bg-ok-soft text-ok border-transparent", warn: "bg-warn-soft text-warn border-transparent", bad: "bg-mark-soft text-mark border-transparent" }
export type Tone = keyof typeof tones
export const Badge = ({ tone = "neutral", className, ...p }: ComponentProps<"span"> & { tone?: Tone }) =>
  <span className={cn("inline-flex items-center gap-1 rounded border px-1.5 py-px text-xs whitespace-nowrap", tones[tone], className)} {...p} />
export const Notice = ({ tone = "warn", className, ...p }: ComponentProps<"div"> & { tone?: Tone }) =>
  <div role="note" className={cn("rounded-md border px-3 py-2 text-[13px]", tones[tone], className)} {...p} />

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-sunken px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-md text-[13px] text-muted">{children}</div>}
      {action && <div className="mt-4 flex justify-center gap-2">{action}</div>}
    </div>
  )
}

export function Dialog({ open, onOpenChange, title, description, children, wide }:
  { open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: string; children: ReactNode; wide?: boolean }) {
  return (
    <DialogP.Root open={open} onOpenChange={onOpenChange}>
      <DialogP.Portal>
        <DialogP.Overlay className="fixed inset-0 z-40 bg-ink/40" />
        <DialogP.Content {...(description ? {} : { "aria-describedby": undefined })}
          className={cn("fixed top-1/2 left-1/2 z-50 max-h-[88dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg bg-surface p-5 shadow-xl", wide ? "max-w-4xl" : "max-w-lg")}>
          <DialogP.Title className="pr-8 text-base font-semibold">{title}</DialogP.Title>
          {description && <DialogP.Description className="mt-1 text-[13px] text-muted">{description}</DialogP.Description>}
          <DialogP.Close className="absolute top-4 right-4 rounded p-1 hover:bg-sunken" aria-label="關閉"><X className="size-4" /></DialogP.Close>
          <div className="mt-4">{children}</div>
        </DialogP.Content>
      </DialogP.Portal>
    </DialogP.Root>
  )
}

/** 危險或不可逆操作前的確認 */
export function Confirm({ open, onOpenChange, title, children, confirmLabel, onConfirm }:
  { open: boolean; onOpenChange: (o: boolean) => void; title: string; children: ReactNode; confirmLabel: string; onConfirm: () => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title}>
      <div className="text-sm">{children}</div>
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="outline" onClick={() => onOpenChange(false)}>取消</Button>
        <Button variant="danger" onClick={() => { onConfirm(); onOpenChange(false) }}>{confirmLabel}</Button>
      </div>
    </Dialog>
  )
}

/** 受控或非受控分頁：<Tabs tabs={[{value,label,content}]} /> */
export function Tabs({ tabs, value, onValueChange }: { tabs: { value: string; label: ReactNode; content: ReactNode }[]; value?: string; onValueChange?: (v: string) => void }) {
  return (
    <TabsP.Root {...(value !== undefined ? { value } : { defaultValue: tabs[0]?.value })} onValueChange={onValueChange}>
      <TabsP.List className="mb-4 flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t) => (
          <TabsP.Trigger key={t.value} value={t.value} className="-mb-px border-b-2 border-transparent px-3 py-2 whitespace-nowrap text-muted hover:text-ink data-[state=active]:border-brand data-[state=active]:font-medium data-[state=active]:text-brand">{t.label}</TabsP.Trigger>
        ))}
      </TabsP.List>
      {tabs.map((t) => <TabsP.Content key={t.value} value={t.value}>{t.content}</TabsP.Content>)}
    </TabsP.Root>
  )
}

export function Checkbox({ checked, onCheckedChange, label, disabled }: { checked: boolean; onCheckedChange: (c: boolean) => void; label: ReactNode; disabled?: boolean }) {
  const id = useId()
  return (
    <span className="flex items-start gap-2">
      <CheckboxP.Root id={id} checked={checked} disabled={disabled} onCheckedChange={(c) => onCheckedChange(c === true)}
        className="mt-0.5 grid size-4 shrink-0 place-items-center rounded border border-muted/60 bg-surface data-[state=checked]:border-brand data-[state=checked]:bg-brand">
        <CheckboxP.Indicator><Check className="size-3 text-white" strokeWidth={3} /></CheckboxP.Indicator>
      </CheckboxP.Root>
      <label htmlFor={id} className="cursor-pointer">{label}</label>
    </span>
  )
}
export function Switch({ checked, onCheckedChange, label }: { checked: boolean; onCheckedChange: (c: boolean) => void; label: ReactNode }) {
  const id = useId()
  return (
    <span className="flex items-start gap-2.5">
      <SwitchP.Root id={id} checked={checked} onCheckedChange={onCheckedChange} className="mt-0.5 h-5 w-9 shrink-0 rounded-full bg-muted/40 p-0.5 data-[state=checked]:bg-brand">
        <SwitchP.Thumb className="block size-4 rounded-full bg-white transition-transform data-[state=checked]:translate-x-4" />
      </SwitchP.Root>
      <label htmlFor={id} className="cursor-pointer">{label}</label>
    </span>
  )
}

/** 一般資料表（非 APA）。寬表自行水平捲動 */
export const Table = ({ className, ...p }: ComponentProps<"table">) => (
  <div className="relative overflow-x-auto"><table className={cn("w-full border-collapse text-[13px] [&_td]:border-t [&_td]:border-line [&_td]:px-2.5 [&_td]:py-1.5 [&_td]:align-top [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-left [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-muted", className)} {...p} /></div>
)
