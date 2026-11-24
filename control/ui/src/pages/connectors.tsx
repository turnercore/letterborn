import { useState, type FormEvent, type ReactNode } from "react"

import { Problem } from "@/components/notice"
import { SetupPage } from "@/components/setup-page"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { api, type Settings } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction } from "@/lib/use-load"
import { Done } from "@/pages/mind"

type Service = { id: "agentmail" | "exa" | "typesafe" | "pinecone"; name: string; needed: boolean; text: string; how: string; link: [string, string] }

const SERVICES: Service[] = [
  {
    id: "agentmail",
    name: "AgentMail",
    needed: true,
    text: "Their inbox. All your pen pals share one. By email you type: AgentMail’s connector does not pass attachments on. Its free plan adds “Sent via AgentMail” under each letter.",
    how: "Make an inbox, open it and make an API key inside it, so that the key opens nothing else. Make it at",
    link: ["https://console.agentmail.to", "console.agentmail.to"],
  },
  {
    id: "exa",
    name: "Exa",
    needed: true,
    text: "The news from their town, and looking things up before they answer you.",
    how: "Make a key at",
    link: ["https://dashboard.exa.ai/api-keys", "dashboard.exa.ai"],
  },
  {
    id: "typesafe",
    name: "Jev, by TypeSafeAI",
    needed: false,
    text: "Quick, cheap decisions, such as who a letter is for. Without it their own mind decides.",
    how: "Make a key at",
    link: ["https://console.typesafe.ai/home", "console.typesafe.ai"],
  },
  {
    id: "pinecone",
    name: "Pinecone",
    needed: false,
    text: "A long memory. Without it they reread their own papers, which is fine for the first months.",
    how: "Make a key at",
    link: ["https://app.pinecone.io", "app.pinecone.io"],
  },
]

export function ConnectorsPage() {
  return (
    <SetupPage step={4} title="Their connections">
      {({ settings, status }, saved) => {
        const ready = SERVICES.every((service) => !service.needed || settings[service.id]?.connector)
        const living = status.pals.length > 0
        return (
          <div className="flex max-w-2xl flex-col gap-10">
            <p>
              Each key is kept in a connector in your Fly account and lent to their home, which can use it and never sees it. It is tried the moment you give it.
            </p>
            <Group title="What they need">
              {SERVICES.filter((service) => service.needed).map((service) => (
                <Connect key={service.id} service={service} settings={settings} saved={saved} />
              ))}
            </Group>
            <Group title="Extras" text="Each can be added later, under Settings.">
              {SERVICES.filter((service) => !service.needed).map((service) => (
                <Connect key={service.id} service={service} settings={settings} saved={saved} />
              ))}
            </Group>
            <div className="flex flex-col items-start gap-2">
              <Button disabled={!ready && !living} onClick={() => go(living ? "/settings" : "/address")} aria-describedby="missing">
                {living ? "Back to settings" : "Continue"}
              </Button>
              {!ready && !living && (
                <p id="missing" className="text-muted-foreground">
                  AgentMail and Exa come first.
                </p>
              )}
            </div>
          </div>
        )
      }}
    </SetupPage>
  )
}

function Group({ title, text, children }: { title: string; text?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4">
      <div>
        <h2 className="text-xl font-semibold">{title}</h2>
        {text && <p className="text-muted-foreground">{text}</p>}
      </div>
      {children}
    </section>
  )
}

function Connect({ service, settings, saved }: { service: Service; settings: Settings; saved: (now: Settings) => void }) {
  const connected = !!settings[service.id]?.connector
  const [open, setOpen] = useState(service.needed && !connected)
  const [key, setKey] = useState("")
  const { busy, error, act } = useAction()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    act(async () => {
      saved(await api<Settings>(`connect/${service.id}`, { key }))
      setKey("")
      setOpen(false)
    })
  }
  return (
    <article className="flex flex-col gap-4 bg-card p-5 shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-72">
          <h3 className="flex flex-wrap items-center gap-3 text-lg font-semibold">
            {service.name}
            {connected && <Badge variant="secondary">Connected</Badge>}
          </h3>
          <p>{service.text}</p>
          {service.id === "agentmail" && settings.agentmail?.inbox && <Done>{settings.agentmail.inbox}</Done>}
        </div>
        {!open && (
          <Button variant="outline" onClick={() => setOpen(true)} aria-label={`${connected ? "Change" : "Add"} the ${service.name} key`}>
            {connected ? "Change" : "Add"}
          </Button>
        )}
      </div>
      {open && (
        <form className="flex flex-col items-start gap-4" onSubmit={submit}>
          {error && <Problem title="It was not connected">{error}</Problem>}
          <Field>
            <FieldLabel htmlFor={service.id}>Key</FieldLabel>
            <Input id={service.id} type="password" autoComplete="off" required value={key} onChange={(event) => setKey(event.target.value)} aria-describedby={`${service.id}-help`} />
            <FieldDescription id={`${service.id}-help`}>
              {service.how}{" "}
              <a href={service.link[0]} target="_blank" rel="noreferrer">
                {service.link[1]}
              </a>
              .
            </FieldDescription>
          </Field>
          <div className="flex gap-3">
            <Button type="submit" disabled={busy}>
              {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
              {busy ? "Connecting" : "Connect"}
            </Button>
            {(connected || !service.needed) && (
              <Button type="button" variant="ghost" disabled={busy} onClick={() => setOpen(false)}>
                Cancel
              </Button>
            )}
          </div>
        </form>
      )}
    </article>
  )
}
