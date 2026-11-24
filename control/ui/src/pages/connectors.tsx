import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"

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
    text: "Their memory is kept in the cloud too, and found by what it means, in any language.",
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
        const connect = (id: Service["id"]) => <Connect key={id} service={SERVICES.find((service) => service.id === id)!} settings={settings} saved={saved} />
        return (
          <div className="flex max-w-2xl flex-col gap-10">
            <p>
              Each key or sign-in is kept in a connector in your Fly account and lent to their home, which can use it and never sees it. It is tried the moment you give it.
            </p>
            <Group title="What they need">
              {SERVICES.filter((service) => service.needed).map(({ id }) => connect(id))}
            </Group>
            <Group title="Their memory" text="Pinecone can be added later, under Settings.">
              <OnSprite text="Built in, no account needed. A SQLite index finds what they remember by its words." lost="this memory" />
              {connect("pinecone")}
            </Group>
            <Group title="Letters and photos" text="Box can be added later, under Settings.">
              <OnSprite text="Built in, no account needed. You find every letter and photo in this panel." lost="these files" />
              <Box connected={!!settings.box?.connector} saved={saved} />
            </Group>
            <Group title="Extra" text="It can be added later, under Settings.">
              {connect("typesafe")}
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
    <Card
      name={service.name}
      badge={connected && "Connected"}
      text={
        <>
          <p>{service.text}</p>
          {service.id === "agentmail" && settings.agentmail?.inbox && <Done>{settings.agentmail.inbox}</Done>}
        </>
      }
      button={
        !open && (
          <Button variant="outline" onClick={() => setOpen(true)} aria-label={`${connected ? "Change" : "Add"} the ${service.name} key`}>
            {connected ? "Change" : "Add"}
          </Button>
        )
      }
    >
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
    </Card>
  )
}

/** What is always there. The connector below it is kept as well, not instead. */
function OnSprite({ text, lost }: { text: string; lost: string }) {
  return (
    <Card
      name="On this Sprite"
      badge="In use"
      text={
        <>
          <p>{text}</p>
          <p className="mt-2 text-muted-foreground">Stored on your Sprite’s disk. If something happens to your Sprite, {lost} could be lost.</p>
        </>
      }
    />
  )
}

function Box({ connected, saved }: { connected: boolean; saved: (now: Settings) => void }) {
  const [link, setLink] = useState<string | null>(null)
  const { busy, error, act } = useAction()
  const [done, setDone] = useState(false)
  const there = useRef<HTMLAnchorElement>(null)
  const add = useRef<HTMLButtonElement>(null)
  const was = useRef(false)
  useEffect(() => {
    if (link) there.current?.focus()
    else if (was.current) add.current?.focus() // what had the focus is gone
    was.current = !!link
  }, [link])
  const start = () => act(async () => setLink((await api<{ link: string }>("box/start", {})).link))
  const finish = () =>
    act(async () => {
      saved(await api<Settings>("box", {}))
      setDone(true)
      setLink(null)
    })
  return (
    <Card
      name="Box"
      badge={connected && "Connected"}
      text={
        <>
          <p>A photo inbox and an archive in the cloud: photos of letters written by hand come in here, and a copy of each letter is filed, in a folder per pen pal.</p>
          <p className="mt-2">
            Use a Box account kept only for this. The connection can open the whole account, though only its folder “Letterborn” is used. Letters on paper carry your address, so keep that folder private.
          </p>
          {connected && (
            <details className="mt-2">
              <summary className="cursor-pointer underline">How to send a letter by photo</summary>
              <p className="mt-2">
                Put it in Letterborn/Inbox as JPEG, PNG or PDF: up to 20 pages and 50 MB. Loose pictures together are one letter, so is a PDF, and so is a folder. From the Inbox it goes to whoever it names; from the folder “To” and a name it goes to that pen pal. The folder with only their name is the archive. It is taken by the first daily run half an hour or more later. On an iPhone, set the camera to “Most Compatible”, or it makes HEIC, which cannot be read.
              </p>
              <p className="mt-2">Nothing is ever deleted from Box: that is yours to do. Box ends the connection when it is unused for 60 days. Sign in again then.</p>
            </details>
          )}
        </>
      }
      button={
        !link && (
          <Button ref={add} variant="outline" disabled={busy} onClick={start} aria-label={connected ? "Sign in again to Box" : "Add Box"}>
            {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
            {connected ? "Sign in again" : "Add"}
          </Button>
        )
      }
    >
      <p role="status" className="sr-only">
        {done && !link && "Box is connected."}
      </p>
      {error && <Problem title="It was not connected">{error}</Problem>}
      {link && (
        <div className="flex flex-col items-start gap-4">
          <p>Signing in opens a new tab, which ends at Sprites. Then come back here.</p>
          <div className="flex flex-wrap gap-3">
            <Button asChild>
              <a ref={there} href={link} target="_blank" rel="noreferrer">
                Sign in at Box
              </a>
            </Button>
            <Button variant="outline" disabled={busy} onClick={finish}>
              {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
              {busy ? "Connecting" : "I have signed in"}
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => setLink(null)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </Card>
  )
}

function Card({ name, badge, text, button, children }: { name: string; badge: string | false; text: ReactNode; button?: ReactNode; children?: ReactNode }) {
  return (
    <article className="flex flex-col gap-4 bg-card p-5 shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-72">
          <h3 className="flex flex-wrap items-center gap-3 text-lg font-semibold">
            {name}
            {badge && <Badge variant="secondary">{badge}</Badge>}
          </h3>
          {text}
        </div>
        {button}
      </div>
      {children}
    </article>
  )
}
