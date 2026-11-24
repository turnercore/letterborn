import { CheckIcon } from "lucide-react"
import { useState, type FormEvent, type ReactNode } from "react"

import { Problem } from "@/components/notice"
import { SetupPage } from "@/components/setup-page"
import { Button } from "@/components/ui/button"
import { Field, FieldContent, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Spinner } from "@/components/ui/spinner"
import { api, type Codex, type Settings, type Setup } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"
import { PROVIDERS } from "@/lib/words"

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
      <p>Who thinks and writes for your pen pals? They use your own subscription or key, from their own home.</p>
      <RadioGroup value={provider} onValueChange={choose} disabled={test.busy} aria-label="Provider">
        {PROVIDERS.map(([name, title, text]) => (
          <Field key={name} orientation="horizontal">
            <RadioGroupItem value={name} id={name} />
            <FieldContent>
              <FieldLabel htmlFor={name}>{title}</FieldLabel>
              <FieldDescription>{text}</FieldDescription>
            </FieldContent>
          </Field>
        ))}
      </RadioGroup>

      {provider === "claude" && <Claude sprite={sprite} />}
      {provider === "codex" && <ChatGpt />}
      {provider === "openrouter" && <OpenRouter connected={!!settings.provider.base_url} saved={saved} changed={() => setWorks(null)} />}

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
          {works && <Button onClick={() => go(status.pals.length ? "/settings" : "/connectors")}>{status.pals.length ? "Back to settings" : "Continue"}</Button>}
          <Button variant={works ? "outline" : "default"} disabled={test.busy || (provider === "openrouter" && !settings.provider.base_url)} onClick={ask}>
            {works ? "Test again" : "Test it"}
          </Button>
        </div>
      </div>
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

function OpenRouter({ connected, saved, changed }: { connected: boolean; saved: (now: Settings) => void; changed: () => void }) {
  const [key, setKey] = useState("")
  const { busy, error, act } = useAction()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    act(async () => {
      saved(await api<Settings>("connect/openrouter", { key }))
      setKey("")
      changed()
    })
  }
  return (
    <form className="flex flex-col items-start gap-4" onSubmit={submit}>
      {error && <Problem title="The key was not kept">{error}</Problem>}
      <Field>
        <FieldLabel htmlFor="key">{connected ? "Another OpenRouter key" : "OpenRouter key"}</FieldLabel>
        <Input id="key" type="password" autoComplete="off" required value={key} onChange={(event) => setKey(event.target.value)} aria-describedby="key-help" />
        <FieldDescription id="key-help">
          Make one at{" "}
          <a href="https://openrouter.ai/settings/keys" target="_blank" rel="noreferrer">
            openrouter.ai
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
