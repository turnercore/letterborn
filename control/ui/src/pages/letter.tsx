import { useState, type FormEvent } from "react"

import { Link } from "@/components/link"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Waking } from "@/components/waking"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { api, picture, type Overview, type Penpal } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad } from "@/lib/use-load"
import { Done } from "@/pages/mind"

/** The newest pen pal's first letter, and the code that came with it. */
export function LetterPage() {
  const { data, error, load } = useLoad<Overview>("overview")
  const status = data?.status
  const newest = status?.births.findLast((birth) => birth.pal && status.pals.some((pal) => pal.pal === birth.pal))?.pal
  const pal = status?.pals.find((one) => one.pal === newest) ?? status?.pals.at(-1)
  const confirmed = !!status?.owner?.email_confirmed
  const sent = status && pal && !status.unsent_email.some((one) => one.pal === pal.pal && one.letter === "0000")
  return (
    <>
      {status?.pals.length === 1 && !confirmed && <p className="-mb-6 text-muted-foreground">Step 7 of 7</p>}
      <Page title={pal ? `${pal.name}’s first letter` : "The first letter"}>
        {!status ? (
          error || data?.problem ? (
            <div className="flex max-w-prose flex-col items-start gap-5">
              <Problem title="Their home could not be reached">{error?.message ?? data?.problem}</Problem>
              <Button onClick={load}>Try again</Button>
            </div>
          ) : (
            <Waking />
          )
        ) : !pal ? (
          <div className="flex flex-col items-start gap-5">
            <p>Nobody lives here yet.</p>
            <Button onClick={() => go("/birth")}>Get a pen pal</Button>
          </div>
        ) : (
          <div className="grid items-start gap-x-14 gap-y-10 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Pages pal={pal.pal} name={pal.name} />
            <div className="flex flex-col gap-8 md:sticky md:top-8">
              <p>
                {sent ? `${pal.name} has just sent you this by email.` : `${pal.name} has written to you. The letter has not gone out by email yet.`}
                {sent && pal.page && (
                  <>
                    {" "}
                    <a className="underline" href={new URL(pal.page, data!.home!.url).href}>
                      Their public diary
                    </a>{" "}
                    opens with it, unless the privacy check held it back.
                  </>
                )}
              </p>
              {confirmed ? <Done>Your email address is confirmed.</Done> : <Confirm name={pal.name} load={load} />}
              <Button className="self-start" variant={confirmed ? "default" : "outline"} onClick={() => go("/")}>
                {confirmed ? "Done" : "Later"}
              </Button>
            </div>
          </div>
        )}
      </Page>
    </>
  )
}

function Pages({ pal, name }: { pal: string; name: string }) {
  const { data, error, load } = useLoad<Penpal>(`penpals/${pal}`)
  const out = data?.letters.find((one) => one.letter === "0000")?.out
  if (!data)
    return error ? (
      <div className="flex flex-col items-start gap-5">
        <Problem title="The letter could not be shown">{error.message}</Problem>
        <Button variant="outline" onClick={load}>
          Try again
        </Button>
      </div>
    ) : (
      <Waking />
    )
  return (
    <div className="flex flex-col gap-6">
      {!out?.pages.length &&
        (out?.text ? (
          <p className="paper p-6 font-heading leading-relaxed break-words whitespace-pre-line shadow-[0_1px_4px_rgb(24_34_92/0.3)]">{out.text}</p>
        ) : (
          <div className="flex flex-col items-start gap-5">
            <p>The letter is not written yet.</p>
            <Button variant="outline" onClick={load}>
              Look again
            </Button>
          </div>
        ))}
      {out?.pages.map((page, i) => (
        <img key={page} src={picture(pal, page, out)} alt={`Page ${i + 1} of ${name}’s handwritten letter`} className="w-full animate-in bg-card shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] duration-1000 fade-in" />
      ))}
    </div>
  )
}

function Confirm({ name, load }: { name: string; load: () => Promise<void> }) {
  const [code, setCode] = useState("")
  const [sent, setSent] = useState("")
  const confirm = useAction()
  const again = useAction()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    confirm.act(async () => {
      await api("owner/confirm", { code })
      await load()
    })
  }
  return (
    <div className="flex flex-col items-start gap-5">
      <form className="flex w-full flex-col items-start gap-4" onSubmit={submit}>
        {confirm.error && <Problem title="That code was not accepted">{confirm.error}</Problem>}
        <Field>
          <FieldLabel htmlFor="code">The code from the email</FieldLabel>
          <Input id="code" required autoComplete="one-time-code" spellCheck={false} maxLength={40} className="max-w-60" value={code} onChange={(event) => setCode(event.target.value)} aria-describedby="code-help" />
          <FieldDescription id="code-help">It shows that the address is yours. {name} answers nobody else.</FieldDescription>
        </Field>
        <Button type="submit" disabled={confirm.busy}>
          {confirm.busy ? "Checking" : "Confirm"}
        </Button>
      </form>
      <div className="flex flex-col items-start gap-2">
        {again.error && <Problem title="The code was not sent">{again.error}</Problem>}
        <p role="status" className="empty:hidden">
          {sent && `Sent to ${sent}.`}
        </p>
        <p className="text-muted-foreground">
          No email? Look in the spam folder, or{" "}
          <Link href="/address" className="underline">
            check the address
          </Link>
          .
        </p>
        <Button variant="ghost" className="-ml-4" disabled={again.busy} onClick={() => again.act(async () => setSent((await api<{ sent: string }>("owner/code", {})).sent))}>
          {again.busy ? "Sending" : "Send the code again"}
        </Button>
      </div>
    </div>
  )
}
