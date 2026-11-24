import { CheckIcon } from "lucide-react"
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"

import { Minds, Painters } from "@/components/minds"
import { Problem } from "@/components/notice"
import { SetupPage } from "@/components/setup-page"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { api, type Codex, type Settings, type Setup } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"
import { hasKey, KEYS, painter as usual, paints, SIGNATURE } from "@/lib/words"

export function MindPage() {
  return (
    <SetupPage step={3} title="A mind for them">
      {(setup, saved) => <Mind setup={setup} saved={saved} />}
    </SetupPage>
  )
}

function Mind({ setup, saved }: { setup: Setup; saved: (now: Settings) => void }) {
  const { settings, sprite, status } = setup
  const [provider, setProvider] = useState(settings.provider.name)
  const [works, setWorks] = useState<string | null>(null)
  const test = useAction()
  const choose = (name: string) => {
    setProvider(name)
    setWorks(null)
  }
  const ask = () =>
    test.act(async () => {
      setWorks(null)
      // Their home keeps the one it had if this one does not answer.
      await api("provider/test", { name: provider })
      if (provider !== settings.provider.name) saved({ ...settings, provider: { ...settings.provider, name: provider, model: undefined } })
      setWorks(provider)
    })
  return (
    <div className="flex max-w-2xl flex-col gap-8">
      <p>Who thinks and writes for your pen pals? They think in their own home, with your subscription or your key.</p>
      <h2 className="text-xl font-semibold">Writer</h2>
      <Minds settings={settings} value={provider} onChange={choose} disabled={test.busy} />

      {provider === "claude" && <Claude sprite={sprite} />}
      {provider === "codex" && <ChatGpt />}
      <Key key={provider} settings={settings} name={provider} saved={saved} changed={() => setWorks(null)} />

      <div className="flex flex-col items-start gap-4">
        {test.error && <Problem title="It did not answer">{test.error}</Problem>}
        <p role="status" className="empty:hidden">
          {test.busy ? (
            <span className="flex items-center gap-3">
              <Spinner aria-hidden="true" />
              Asking it to read a picture. This can take most of a minute.
            </span>
          ) : works ? (
            <Done>It answered. Your pen pals can think.</Done>
          ) : null}
        </p>
        <div className="flex flex-wrap gap-3">
          <Button variant={works ? "outline" : "default"} disabled={test.busy || !hasKey(settings, provider)} onClick={ask}>
            {works ? "Test again" : "Test it"}
          </Button>
        </div>
      </div>

      {settings.portrait && <Portraits settings={settings} mind={provider} saved={saved} />}

      {works && (
        <Button className="self-start" onClick={() => go(status.pals.length ? "/settings" : "/connectors")}>
          {status.pals.length ? "Back to settings" : "Continue"}
        </Button>
      )}
    </div>
  )
}

/** Saved the moment it is chosen, or the moment it has its key. */
function Portraits({ settings, mind, saved }: { settings: Settings; mind: string; saved: (now: Settings) => void }) {
  const [chosen, setPainter] = useState<string | null>(null)
  const painter = chosen ?? usual(settings, mind)
  const { busy, error, act } = useAction()
  const [done, setDone] = useState(false)
  const tried = useRef<string | null>(null)
  const ready = hasKey(settings, painter)
  const kept = painter === (settings.portrait?.provider ?? "")
  // What nobody chose follows the writer, and not one that is only being looked at.
  const meant = chosen !== null || mind === settings.provider.name
  useEffect(() => {
    if (kept) tried.current = null
    if (busy || kept || !ready || !meant || tried.current === painter) return
    tried.current = painter // not again if it is refused
    setDone(false)
    act(async () => {
      saved(await api<Settings>("settings", { portrait: { provider: painter || null, model: null } }))
      setDone(true)
    })
  }, [painter, ready, kept, meant, busy])
  return (
    <section aria-labelledby="portraits" className="flex flex-col gap-5">
      <div>
        <h2 id="portraits" className="text-xl font-semibold">
          Portrait maker
        </h2>
        <p className="text-muted-foreground">Who paints their portraits? It need not be who writes.</p>
      </div>
      <Painters settings={settings} mind={mind} value={painter} onChange={setPainter} />
      <p role="status" className="empty:hidden">
        {kept && done ? <Done>Saved.</Done> : !ready && chosen !== null ? "It is saved once its key is connected." : null}
      </p>
      {error && <Problem title="This was not saved">{error}</Problem>}
      {painter !== mind && painter === "codex" && <ChatGpt />}
      {painter !== mind && <Key key={painter} settings={settings} name={painter} saved={saved} />}
      {/* Their home paints with what is saved. */}
      {ready && !busy && kept && painter !== SIGNATURE && (painter || (paints(mind) && mind === settings.provider.name)) && <PaintTest key={painter || mind} />}
    </section>
  )
}

function PaintTest() {
  const [works, setWorks] = useState(false)
  const { busy, error, act } = useAction()
  const paint = () =>
    act(async () => {
      setWorks(false)
      await api("portrait/test", {})
      setWorks(true)
    })
  return (
    <div className="flex flex-col items-start gap-4">
      {error && <Problem title="It did not paint">{error}</Problem>}
      <p role="status" className="empty:hidden">
        {busy ? (
          <span className="flex items-center gap-3">
            <Spinner aria-hidden="true" />
            Painting a small picture. This can take most of a minute.
          </span>
        ) : works ? (
          <Done>It painted.</Done>
        ) : null}
      </p>
      <Button variant="outline" disabled={busy} onClick={paint}>
        {works ? "Paint another test picture" : "Paint a test picture"}
      </Button>
    </div>
  )
}

export function Done({ children }: { children: ReactNode }) {
  return (
    <span className="flex items-center gap-2 font-semibold">
      <CheckIcon className="size-5 shrink-0" aria-hidden="true" />
      <span>{children}</span>
    </span>
  )
}

function Claude({ sprite }: { sprite: string }) {
  return (
    <ol className="flex list-decimal flex-col gap-4 pl-5">
      <li>
        <p>
          On your own computer, open their home’s console. It needs the{" "}
          <a className="underline" href="https://docs.fly.io/sprites/quickstart">
            Sprite command
          </a>
          , signed in to the same Fly account.
        </p>
        <pre className="mt-2 w-full overflow-x-auto bg-card p-4 select-all">sprite console -s {sprite}</pre>
      </li>
      <li>
        <p>
          There, type <code className="font-semibold">claude auth login</code> and follow what it says. You sign in with Anthropic directly; this page never sees it.
        </p>
      </li>
      <li>Come back and test it.</li>
    </ol>
  )
}

function ChatGpt() {
  const { data, error, load, setData } = useLoad<Codex>("codex")
  const start = useAction()
  useRepeat(!!data?.waiting, 4000, load)
  return (
    <div className="flex flex-col items-start gap-4">
      {error && <Problem>{error.message}</Problem>}
      {start.error && <Problem>{start.error}</Problem>}
      {data?.problem && !data.signed_in && !data.waiting && <Problem title="The sign-in did not finish">{data.problem}</Problem>}
      <div role="status" className="empty:hidden">
        {data?.signed_in ? (
          <Done>Signed in to ChatGPT.</Done>
        ) : data?.waiting && data.link && data.code ? (
          <div className="flex flex-col gap-3">
            <p>
              Open{" "}
              <a className="font-semibold underline" href={data.link} target="_blank" rel="noreferrer">
                {data.link.replace("https://", "")}
              </a>
              , sign in, and enter this code:
            </p>
            <p className="bg-card px-5 py-3 text-center font-heading text-3xl font-semibold tracking-widest select-all">{data.code}</p>
            <p className="flex items-center gap-3 text-muted-foreground">
              <Spinner aria-hidden="true" />
              Waiting for you. The code runs out after 15 minutes.
            </p>
          </div>
        ) : data?.waiting ? (
          <p className="flex items-center gap-3">
            <Spinner aria-hidden="true" />
            Asking OpenAI for a code
          </p>
        ) : null}
      </div>
      {data && !data.signed_in && !data.waiting && (
        <>
          <p className="text-muted-foreground">
            Your ChatGPT account must allow device codes: in ChatGPT, under Settings, Security.
          </p>
          <Button variant="outline" disabled={start.busy} onClick={() => start.act(async () => setData(await api<Codex>("codex", {})))}>
            {start.busy ? "Asking" : "Get a sign-in code"}
          </Button>
        </>
      )}
    </div>
  )
}

function Key({ settings, name, saved, changed }: { settings: Settings; name: string; saved: (now: Settings) => void; changed?: () => void }) {
  const [key, setKey] = useState("")
  const { busy, error, act } = useAction()
  const found = KEYS.find(([one]) => one === name)
  if (!found) return null
  const [, title, , page] = found
  const connected = hasKey(settings, name)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    act(async () => {
      saved(await api<Settings>(`connect/${name}`, { key }))
      setKey("")
      changed?.()
    })
  }
  return (
    <form className="flex flex-col items-start gap-4" onSubmit={submit}>
      {error && <Problem title="The key was not kept">{error}</Problem>}
      <Field>
        <FieldLabel htmlFor={`key-${name}`}>{connected ? `Another ${title} key` : `${title} key`}</FieldLabel>
        <Input id={`key-${name}`} type="password" autoComplete="off" required value={key} onChange={(event) => setKey(event.target.value)} aria-describedby={`key-${name}-help`} />
        <FieldDescription id={`key-${name}-help`}>
          Make one at{" "}
          <a href={`https://${page}`} target="_blank" rel="noreferrer">
            {page.split("/")[0]}
          </a>
          . It is kept in a connector in your Fly account; their home can use it and never sees it.
        </FieldDescription>
      </Field>
      {connected && <Done>A key is connected.</Done>}
      <Button type="submit" variant="outline" disabled={busy}>
        {busy ? "Connecting" : "Connect"}
      </Button>
    </form>
  )
}
