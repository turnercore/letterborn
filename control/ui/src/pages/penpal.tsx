import { useEffect, useRef, useState } from "react"

import { Confirm } from "@/components/confirm"
import { GoAhead } from "@/components/go-ahead"
import { Happened, More } from "@/components/happened"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Pulse } from "@/components/pulse"
import { Scans } from "@/components/scans"
import { Sheets } from "@/components/sheets"
import { Stamp } from "@/components/stamp"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { Waking } from "@/components/waking"
import { api, picture, type Between, type HomeReply, type Letter, type Penpal } from "@/lib/api"
import { go, usePath } from "@/lib/router"
import { useAction, useLoad } from "@/lib/use-load"
import { count, mail, plainDate, sealed, when } from "@/lib/words"

export function PenpalPage() {
  const slug = usePath().split("/")[2]
  const { data: pal, error, load, setData } = useLoad<Penpal>(`penpals/${slug}`)
  const { data: at } = useLoad<HomeReply>("home")
  const url = at?.home?.url
  const change = (how: (now: Penpal) => Partial<Penpal>) => setData((now) => now && { ...now, ...how(now) })
  if (!pal)
    return (
      <Page title={error ? "They could not be reached" : "One moment"}>
        {error ? (
          <div className="flex max-w-prose flex-col items-start gap-5">
            <Problem title="This page could not be read">{error.message}</Problem>
            <Button onClick={load}>Try again</Button>
          </div>
        ) : (
          <Waking />
        )}
      </Page>
    )
  return (
    <>
      <Page title={pal.name}>
        {error && <Problem title="This page could not be brought up to date">{error.message}</Problem>}
        <div className="flex flex-col-reverse justify-between gap-x-20 gap-y-10 sm:flex-row">
          <div className="flex min-w-0 flex-1 flex-col gap-5">
            <p className="text-xl leading-snug">
              {pal.place.name}, {pal.place.country}
            </p>
            <p>
              {new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: pal.place.timezone }).format()} there
              {pal.weather && `; last time they looked it was ${pal.weather.temperature} °C, ${pal.weather.now}`}. {count(pal.days_lived, "day")} lived, {count(pal.totals.received, "letter")} from you,{" "}
              {count(pal.totals.replied, "reply", "replies")}.
            </p>
            <Pulse pal={pal} />
            <Care pal={pal} url={url} change={change} />
          </div>
          <div className="self-center pl-14 sm:self-start">
            <Stamp
              large
              picture={pal.avatar && url ? new URL(pal.avatar, url).href : null}
              signed={url && pal.avatar?.includes("portrait") ? new URL(`/${pal.pal}/signature.webp`, url).href : undefined}
              name={pal.name} place={pal.place.name} mark={[pal.days_lived, pal.days_lived === 1 ? "day" : "days"]} />
          </div>
        </div>
      </Page>
      <section aria-labelledby="letters" className="mt-6 flex flex-col gap-10">
        <h2 id="letters" className="text-2xl font-semibold">
          Letters
        </h2>
        <ol className="flex flex-col gap-12">
          {pal.letters.toReversed().map((one) => (
            <Exchange key={one.letter} pal={pal} one={one} change={change} load={load} />
          ))}
        </ol>
      </section>
      {!!pal.between?.length && (
        <section aria-labelledby="between" className="mt-6 flex flex-col gap-10">
          <div>
            <h2 id="between" className="text-2xl font-semibold">
              Between pen pals
            </h2>
            <p className="text-muted-foreground">Letters that never left the house.</p>
          </div>
          <ol className="grid gap-x-12 gap-y-10 md:grid-cols-2">
            {pal.between.slice(0, 4).map((one) => (
              <Note key={one.id} pal={pal} one={one} />
            ))}
          </ol>
          {pal.between.length > 4 && (
            <More name={count(pal.between.length - 4, "earlier letter")}>
              <ol className="grid gap-x-12 gap-y-10 pt-4 md:grid-cols-2">
                {pal.between.slice(4).map((one) => (
                  <Note key={one.id} pal={pal} one={one} />
                ))}
              </ol>
            </More>
          )}
        </section>
      )}
      <section aria-labelledby="diary" className="mt-6 flex flex-col gap-6">
        <h2 id="diary" className="text-2xl font-semibold">
          Diary
        </h2>
        {!pal.diary.length && <p>No day written yet.</p>}
        {pal.diary.slice(0, 2).map((one, i) => (
          <Entry key={i} one={one} />
        ))}
        {pal.diary.length > 2 && (
          <More name={count(pal.diary.length - 2, "earlier day")}>
            <div className="flex flex-col gap-6 pt-4">
              {pal.diary.slice(2).map((one, i) => (
                <Entry key={i} one={one} />
              ))}
            </div>
          </More>
        )}
      </section>
      {pal.activity.length > 0 && (
        <section aria-labelledby="activity" className="mt-6 flex max-w-2xl flex-col gap-3">
          <h2 id="activity" className="text-2xl font-semibold">
            Lately
          </h2>
          <More name={`What happened to ${pal.name}`}>
            <Happened activity={pal.activity} />
          </More>
        </section>
      )}
      <Soul pal={pal} />
    </>
  )
}

type Change = (how: (now: Penpal) => Partial<Penpal>) => void

function Care({ pal, url, change }: { pal: Penpal; url?: string; change: Change }) {
  const pause = useAction()
  const archive = useAction()
  const [asking, setAsking] = useState(false)
  return (
    <div className="flex flex-col items-start gap-3">
      {pal.paused && (
        <p>
          <Badge variant="secondary">Paused</Badge> Post is kept for {pal.name}, but nothing is read, lived or answered.
        </p>
      )}
      {pause.error && <Problem>{pause.error}</Problem>}
      <div className="flex flex-wrap gap-3">
        {url && (
          <Button asChild>
            <a href={new URL(pal.page, url).href}>Public diary</a>
          </Button>
        )}
        <Button
          variant="outline"
          disabled={pause.busy}
          onClick={() =>
            pause.act(async () => {
              const { paused } = await api<{ paused: boolean }>(`penpals/${pal.pal}/pause`, { paused: !pal.paused })
              change(() => ({ paused }))
            })
          }
        >
          {pause.busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
          {pal.paused ? "Go on" : "Pause"}
        </Button>
        <Button variant="ghost" onClick={() => setAsking(true)}>
          Archive
        </Button>
      </div>
      <Confirm
        open={asking}
        title={`Archive ${pal.name}?`}
        yes={`Archive ${pal.name}`}
        no={`Keep ${pal.name}`}
        busy={archive.busy}
        onNo={() => setAsking(false)}
        onYes={() =>
          archive.act(async () => {
            await api(`penpals/${pal.pal}/archive`, {})
            go("/", "replace")
          })
        }
      >
        <p>{pal.name} stops living and writing, and their diary page is taken down. Their letters and papers stay in the house, and somebody else can move in. This page cannot bring them back.</p>
        {archive.error && <Problem>{archive.error}</Problem>}
      </Confirm>
    </div>
  )
}

const STATES: Record<string, string> = { ready: "Waiting to go out", sending: "Being sent", release: "Released, not out yet", redraw: "Is drawn again with the next run", held: "Held for you", failed: "Could not be sent", waiting: "Ready to be posted, once you say so", discarded: "Discarded, and never posted" }
const CHANNELS: Record<string, string> = { email: "Email", paper: "Paper", box: "Photo" }

/** Where their letter is. */
function state({ status, handed, sent, delivery }: NonNullable<Letter["out"]>) {
  if (STATES[status]) return STATES[status]
  if (handed) return `Handed to the post ${when(handed)}`
  return sent ? `Went out ${when(sent)}${delivery ? `, ${delivery}` : ""}` : status
}

function Exchange({ pal, one, change, load }: { pal: Penpal; one: Letter; change: Change; load: () => void }) {
  const { busy, error, act } = useAction()
  const update = (how: Partial<NonNullable<Letter["out"]>>) =>
    change((now) => ({ letters: now.letters.map((each) => (each.letter === one.letter && each.out ? { ...each, out: { ...each.out, ...how } } : each)) }))
  const choose = (choice: string) =>
    act(async () => {
      const { status } = await api<{ status: string }>(`penpals/${pal.pal}/letters/${one.letter}/${choice}`, {})
      update({ status })
    })
  const scans = one.in?.files.filter((file) => /\.(png|jpe?g|webp)$/.test(file)) ?? []
  const papers = one.in?.files.filter((file) => file.endsWith(".pdf")) ?? []
  const out = one.out
  const reply = useRef<HTMLDivElement>(null)
  const chose = useRef(false)
  useEffect(() => {
    if (chose.current) reply.current?.focus({ preventScroll: true }) // the button that had it is gone
    chose.current = false
  }, [out?.status])
  const choices = out?.choices ?? []
  const sheets = !!out?.pages.length && <Sheets pages={out.pages.map((page) => picture(pal.pal, page, out))} of={`${pal.name}’s letter`} />
  const words = out?.text && <Words text={out.text} open={!out.pages.length} />
  const waits = choices.includes("discard")
  return (
    <li className="grid items-start gap-x-12 gap-y-8 border-t border-input pt-6 md:grid-cols-2">
      {one.in ? (
        <div className="flex min-w-0 flex-col gap-4">
          <Head title="You" channel={one.in.channel} text={`Came ${when(one.in.received)}`} />
          {one.error && <Problem title="This letter gave trouble">{one.error}</Problem>}
          {scans.length > 0 && !papers.length && <Sheets pages={scans.map((file) => picture(pal.pal, file))} of={`your letter to ${pal.name}`} />}
          {papers.length > 0 && <Scans from={`penpals/${pal.pal}/letters/${one.letter}/pages`} files={papers.map((file) => picture(pal.pal, file))} of={`your letter to ${pal.name}`} />}
          {one.in.text ? <Words text={one.in.text} open={!scans.length} /> : <p className="text-muted-foreground">Not read yet.</p>}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <h3 className="font-semibold">{Number(one.letter) ? "Unprompted" : "The first letter"}</h3>
          <p>{Number(one.letter) ? `${pal.name} wrote without having been written to.` : `How ${pal.name} began.`}</p>
        </div>
      )}
      <div ref={reply} tabIndex={-1} aria-label={out ? `${mail(pal.name, one.letter, out.proactive)}: ${state(out)}` : undefined} role="group" className="flex min-w-0 flex-col gap-4 outline-none">
        {out ? (
          <>
            <Head
              title={pal.name}
              channel={out.channel}
              text={state(out)}
            />
            {sealed(out) ? (
              <More name="Read it here">
                <div className="flex flex-col gap-4 pt-3">
                  {sheets}
                  {words}
                </div>
              </More>
            ) : (
              sheets
            )}
            {out.reason && !["sent", "waiting"].includes(out.status) && <p className="text-destructive first-letter:uppercase">{out.reason}</p>}
            {waits && (
              <GoAhead
                pal={pal.pal}
                letter={one.letter}
                of={mail(pal.name, one.letter, out.proactive)}
                release={out.status !== "release"}
                onDone={(status) => {
                  chose.current = true
                  update(status === "release" ? { status, reason: null } : { status, reason: null, choices: [] })
                  if (status === "sending") setTimeout(load, 20_000) // by then it is known what became of it
                }}
              />
            )}
            {choices.length > 0 && !waits && (
              <div className="flex flex-col items-start gap-3">
                {error && <Problem>{error}</Problem>}
                <div className="flex flex-wrap gap-3">
                  {choices.includes("release") && out.pages.length > 0 && (
                    <Button disabled={busy || out.status === "release"} onClick={() => choose("release")}>
                      Send it as it is
                    </Button>
                  )}
                  {choices.includes("redraw") && (
                    <Button variant="outline" disabled={busy || out.status === "redraw"} onClick={() => choose("redraw")}>
                      Draw it again
                    </Button>
                  )}
                </div>
              </div>
            )}
            {!sealed(out) && words}
          </>
        ) : (
          <p className="text-muted-foreground">No reply yet.</p>
        )}
      </div>
    </li>
  )
}

function Head({ title, channel, text }: { title: string; channel: string; text: string }) {
  return (
    <div>
      <h3 className="flex items-center gap-3 text-lg font-semibold">
        {title}
        <Badge variant={channel === "email" ? "outline" : "secondary"}>{CHANNELS[channel] ?? channel}</Badge>
      </h3>
      <p className="text-muted-foreground">{text}</p>
    </div>
  )
}

function Note({ pal, one }: { pal: Penpal; one: Between }) {
  return (
    <li className="flex min-w-0 flex-col gap-4 border-t border-input pt-6">
      <div>
        <h3 className="text-lg font-semibold">
          {one.from_name} to {one.to_name}
        </h3>
        <p className="text-muted-foreground first-letter:uppercase">{when(one.written)}</p>
      </div>
      {one.pages.length > 0 && <Sheets pages={one.pages.map((page) => picture(pal.pal, page))} of={`${one.from_name}’s letter to ${one.to_name}`} />}
      <Words text={one.text} open={!one.pages.length} />
    </li>
  )
}

/** A letter's words. On paper when there is no picture of the letter itself. */
function Words({ text, open }: { text: string; open: boolean }) {
  const words = <p className="max-h-96 overflow-y-auto break-words whitespace-pre-line">{text}</p>
  return open ? <div className="paper p-6 font-heading leading-relaxed shadow-[0_1px_4px_rgb(24_34_92/0.3)]">{words}</div> : <More name="Read it as text"><div className="pt-2">{words}</div></More>
}

function Entry({ one }: { one: Penpal["diary"][number] }) {
  return (
    <article className="paper max-w-3xl p-6 shadow-[0_1px_4px_rgb(24_34_92/0.3)] sm:p-9">
      <h3 className="flex items-center gap-3 text-lg font-semibold">
        {plainDate(one.date)}
        {!one.published && <Badge variant="outline">Not published</Badge>}
      </h3>
      <p className="mt-3 font-heading leading-relaxed break-words whitespace-pre-line">{one.text}</p>
    </article>
  )
}

/** Their soul, which is better left unread. */
function Soul({ pal }: { pal: Penpal }) {
  const [asking, setAsking] = useState<"" | "look" | "change">("")
  const [was, setWas] = useState<string | null>(null)
  const [text, setText] = useState("")
  const [done, setDone] = useState(false)
  const { busy, error, act } = useAction()
  const asked = useRef(0)
  const look = () =>
    act(async () => {
      const mine = ++asked.current
      const { soul } = await api<{ soul: string }>(`penpals/${pal.pal}/soul`, {})
      if (mine !== asked.current) return // they thought better of it
      setWas(soul)
      setText(soul)
      setAsking("")
    })
  const change = () =>
    act(async () => {
      await api(`penpals/${pal.pal}/soul/change`, { soul: text })
      setWas(text)
      setDone(true)
      setAsking("")
    })
  return (
    <section aria-label="Soul" className="mt-16 flex flex-col items-start gap-4">
      {was === null ? (
        <button type="button" className="text-[0.9375rem] text-muted-foreground underline-offset-4 hover:underline" onClick={() => setAsking("look")}>
          {pal.name}’s soul
        </button>
      ) : (
        <form
          className="flex w-full max-w-3xl flex-col items-start gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setAsking("change")
          }}
        >
          <Field>
            <FieldLabel htmlFor="soul">{pal.name}’s soul</FieldLabel>
            <Textarea id="soul" required maxLength={20000} autoFocus spellCheck={false} rows={18} value={text} aria-describedby="soul-help" onChange={(event) => { setText(event.target.value); setDone(false) }} />
            <FieldDescription id="soul-help">It is never published. A change counts from the next run on.</FieldDescription>
          </Field>
          <p role="status" className="empty:hidden">
            {done && "Saved."}
          </p>
          <div className="flex flex-wrap gap-3">
            <Button type="submit" variant="outline" disabled={text === was}>
              Change who {pal.name} is
            </Button>
            <Button type="button" variant="ghost" onClick={() => { setWas(null); setDone(false) }}>
              Close
            </Button>
          </div>
        </form>
      )}
      <Confirm open={asking === "look"} title={`Look into ${pal.name}’s soul?`} yes="Look anyway" no="Leave it be" busy={busy} harmless onYes={look} onNo={() => { asked.current++; setAsking("") }}>
        <p>This is the private page that {pal.name} is made from: what they hide, what they want, where they are going. You are meant to find it out slowly, by writing. Reading it breaks the spell, and you cannot unread it.</p>
        {error && <Problem>{error}</Problem>}
      </Confirm>
      <Confirm open={asking === "change"} title={`Change who ${pal.name} is?`} yes="Change them" no="Leave them be" busy={busy} onYes={change} onNo={() => setAsking("")}>
        <p>From the next run on, {pal.name} thinks, remembers and writes as this new person. Letters already sent stay as they are, and may no longer fit. The old soul is not kept.</p>
        {error && <Problem>{error}</Problem>}
      </Confirm>
    </section>
  )
}
