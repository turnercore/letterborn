import { useState, type FormEvent } from "react"

import { Problem } from "@/components/notice"
import { SetupPage } from "@/components/setup-page"
import { Button } from "@/components/ui/button"
import { Field, FieldContent, FieldDescription, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { api, type PaperTest, type Settings, type Setup } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction } from "@/lib/use-load"

export function AddressPage() {
  return (
    <SetupPage step={5} title="Your address">
      {(setup, saved) => <Address setup={setup} saved={saved} />}
    </SetupPage>
  )
}

function Address({ setup: { settings, status }, saved }: { setup: Setup; saved: (now: Settings) => void }) {
  const living = status.pals.length > 0
  const had = !!settings.pingen?.client_id
  const [name, setName] = useState(settings.owner?.name ?? "")
  const [email, setEmail] = useState(settings.owner?.email ?? "")
  const [paper, setPaper] = useState(had)
  const [address, setAddress] = useState((settings.owner?.postal_address ?? []).join("\n"))
  const [scanbox, setScanbox] = useState(settings.dropscan?.scanbox ?? "")
  const [token, setToken] = useState("")
  const [client, setClient] = useState(settings.pingen?.client_id ?? "")
  const [secret, setSecret] = useState("")
  const { busy, error, act } = useAction()
  const lines = address.split("\n").map((line) => line.trim()).filter(Boolean)
  const number = scanbox.replace(/^#/, "").trim()

  const save = (event: FormEvent) => {
    event.preventDefault()
    act(async () => {
      if (paper && (lines.length < 2 || lines.length > 6)) throw new Error("Your postal address needs 2 to 6 lines.")
      // Saved as it goes, so what worked is kept when a later part is refused.
      saved(await api<Settings>("settings", { owner: { name: name.trim() || null, email: email.trim(), ...(paper && { postal_address: lines }) } }))
      if (paper) {
        if (token) saved(await api<Settings>("connect/dropscan", { key: token, scanbox: number }))
        if (secret || client !== settings.pingen?.client_id) saved(await api<Settings>("pingen", { client_id: client, client_secret: secret }))
        const { dropscan, pingen } = await api<PaperTest>("paper/test", {})
        // What is in the scanbox before this is old post, and is never answered.
        if (dropscan.ok && !dropscan.begun) await api("post/begin", {})
        const wrong = [dropscan, pingen].filter((one) => !one.ok).map((one) => one.message)
        if (wrong.length) throw new Error(wrong.join(" "))
        // Somebody who lives here may have had it switched off on purpose, in Settings.
        if (!living || !had || !dropscan.begun) saved(await api<Settings>("settings", { paper: { enabled: true } }))
      }
      go(living ? "/settings" : "/birth")
    })
  }
  return (
    <form className="flex max-w-2xl flex-col gap-10" onSubmit={save}>
      <FieldSet>
        <FieldLegend>By email</FieldLegend>
        <FieldGroup>
          <Field>
            <FieldLabel htmlFor="email">Your email address</FieldLabel>
            <Input id="email" type="email" autoComplete="email" required maxLength={200} value={email} onChange={(event) => setEmail(event.target.value)} aria-describedby="email-help" />
            <FieldDescription id="email-help">The only address they write to, and the only one they answer.</FieldDescription>
          </Field>
          <Field>
            <FieldLabel htmlFor="name">Your name</FieldLabel>
            <Input id="name" autoComplete="name" maxLength={100} value={name} onChange={(event) => setName(event.target.value)} aria-describedby="name-help" />
            <FieldDescription id="name-help">Used on envelopes. Your pen pals learn what to call you from your letters.</FieldDescription>
          </Field>
        </FieldGroup>
      </FieldSet>

      <FieldSet>
        <FieldLegend>On paper</FieldLegend>
        <Field orientation="horizontal">
          <FieldContent>
            <FieldLabel htmlFor={had ? undefined : "paper"}>Letters through the actual post</FieldLabel>
            <FieldDescription id="paper-help">
              You write by hand to an address in Berlin, where{" "}
              <a href="https://www.dropscan.de/tarife" target="_blank" rel="noreferrer">
                Dropscan
              </a>{" "}
              scans your letter. Theirs are printed and posted to you by{" "}
              <a href="https://www.pingen.com/en/prices/" target="_blank" rel="noreferrer">
                Pingen
              </a>
              . Both cost money; the links show their prices and countries.
            </FieldDescription>
          </FieldContent>
          {/* Once set up, whether they answer on paper is on the settings page. */}
          {!had && <Switch id="paper" checked={paper} onCheckedChange={setPaper} aria-describedby="paper-help" />}
        </Field>
        {paper && (
          <FieldGroup className="mt-3">
            <Field>
              <FieldLabel htmlFor="address">Your postal address</FieldLabel>
              <Textarea
                id="address"
                required
                rows={5}
                autoComplete="street-address"
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                aria-describedby="address-help"
              />
              <FieldDescription id="address-help">
                As on an envelope, 2 to 6 lines, with the country last. It is only ever printed on their letters to you, and a pen pal never reads it.
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="scanbox">Dropscan scanbox number</FieldLabel>
              <Input id="scanbox" required inputMode="numeric" pattern="#?[0-9]+" title="A number" className="max-w-40" value={scanbox} onChange={(event) => setScanbox(event.target.value)} />
            </Field>
            <Field>
              <FieldLabel htmlFor="token">Dropscan token</FieldLabel>
              <Input
                id="token"
                type="password"
                autoComplete="off"
                required={!settings.dropscan?.connector || number !== settings.dropscan.scanbox}
                placeholder={settings.dropscan?.connector && number === settings.dropscan.scanbox ? "Connected. Leave it empty to keep it." : undefined}
                value={token}
                onChange={(event) => setToken(event.target.value)}
                aria-describedby="token-help"
              />
              <FieldDescription id="token-help">
                Make one at{" "}
                <a href="https://app.dropscan.de" target="_blank" rel="noreferrer">
                  app.dropscan.de
                </a>{" "}
                with the scope scans:read. A wider one works too, but then somebody who broke into their home could forward or destroy your post. Letterborn never does.
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="client">Pingen client ID</FieldLabel>
              <Input id="client" required autoComplete="off" spellCheck={false} value={client} onChange={(event) => setClient(event.target.value)} aria-describedby="client-help" />
              <FieldDescription id="client-help">
                Make an application with client credentials at{" "}
                <a href="https://app.pingen.com" target="_blank" rel="noreferrer">
                  app.pingen.com
                </a>
                , and put some credit on the account.
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="secret">Pingen client secret</FieldLabel>
              <Input
                id="secret"
                type="password"
                autoComplete="off"
                required={!settings.pingen?.client_id || client !== settings.pingen.client_id}
                placeholder={settings.pingen?.client_id ? "Connected. Leave it empty to keep it." : undefined}
                value={secret}
                onChange={(event) => setSecret(event.target.value)}
              />
            </Field>
            <div className="flex flex-col gap-2">
              <p className="font-semibold">Write this on your envelopes</p>
              <address className="relative w-full max-w-md bg-card px-8 py-10 text-lg leading-relaxed not-italic shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0]">
                <span className="absolute top-4 right-4 size-12 border border-dashed border-input" aria-hidden="true" />
                {[name.trim() || "Your name", `Scanbox #${number || "…"}`, "Ehrenbergstr. 16a", "10245 Berlin", "Germany"].map((line) => (
                  <span key={line} className="block">
                    {line}
                  </span>
                ))}
              </address>
              <p className="text-muted-foreground">Your name as Dropscan knows it. Say inside who the letter is for. Post that is in your scanbox already stays unread.</p>
            </div>
          </FieldGroup>
        )}
      </FieldSet>

      <div className="flex flex-col items-start gap-4">
        {error && <Problem title="Not everything could be saved">{error}</Problem>}
        <Button type="submit" disabled={busy}>
          {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
          {busy ? "Saving and checking" : living ? "Save" : "Save and continue"}
        </Button>
      </div>
    </form>
  )
}
