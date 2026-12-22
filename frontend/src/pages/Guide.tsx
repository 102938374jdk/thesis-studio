import { Link } from "react-router-dom"
import { TypeSelect } from "@/components/guide/TypeSelect"
import { ALL, stepsOf } from "@/components/guide/routes"
import { Load, Page } from "@/components/shared"
import { Button, Card, CardTitle, Checkbox, Field } from "@/components/ui"
import { useGet, useProject, useSend } from "@/lib/api"

interface State { type: string; done: string[] }

export default function Guide() {
  const q = useGet<State>("/guide")
  return (
    <Page title="研究步驟" sub="照順序做就好，做完一步勾一步。每一步都可以直接點過去。">
      <Load q={q}>{(s) => <Body s={s} />}</Load>
    </Page>
  )
}

function Body({ s }: { s: State }) {
  const { slug } = useProject()
  const save = useSend<State>((body) => ({ method: "PUT", path: "/guide", body }))
  const now = save.isPending ? save.variables : s
  const route = ALL.find((r) => r.id === now.type) ?? ALL[0]
  const groups = stepsOf(route)
  const all = groups.flatMap((g) => g.items.map((i) => i.t))
  const n = all.filter((t) => now.done.includes(t)).length
  const toggle = (t: string, on: boolean) => save.mutate({ ...now, done: on ? [...now.done, t] : now.done.filter((x) => x !== t) })
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <Field label="你的研究怎麼做？" hint={`${route.eg}。換類型只會換這一頁的步驟，不會動到已經寫好的章節。`} className="min-w-0 max-w-xl flex-1 basis-64">
            <TypeSelect value={route.id} disabled={save.isPending} onChange={(e) => save.mutate({ ...now, type: e.target.value })} />
          </Field>
          <p className="text-muted tabular-nums">完成 {n} / {all.length}</p>
        </div>
      </Card>
      {groups.map((g) => (
        <Card key={g.group}>
          <CardTitle>{g.group}</CardTitle>
          <ol>{g.items.map((i) => (
            <li key={i.t} className="flex flex-wrap items-start gap-x-6 gap-y-2 border-t border-line py-3 first:border-0 first:pt-0 last:pb-0">
              <div className="min-w-0 flex-1 basis-72">
                <Checkbox checked={now.done.includes(i.t)} disabled={save.isPending} onCheckedChange={(on) => toggle(i.t, on)} label={<span className="font-medium">{i.t}</span>} />
                <p className="mt-0.5 pl-6 text-[13px] text-muted">{i.d}</p>
              </div>
              {i.to && <div className="flex flex-wrap gap-2 max-sm:pl-6 sm:max-w-md sm:justify-end">
                {i.to.map(([label, to]) => <Button key={to + label} asChild size="sm" variant="outline"><Link to={`/p/${slug}/${to}`}>{label}</Link></Button>)}
              </div>}
            </li>
          ))}</ol>
        </Card>
      ))}
    </div>
  )
}
