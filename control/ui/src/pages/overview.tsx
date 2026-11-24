import { CheckIcon, MailIcon, MailOpenIcon, NotebookPenIcon, PenLineIcon, PrinterIcon, SendIcon, SproutIcon, TriangleAlertIcon, TruckIcon } from "lucide-react"
import { useEffect, type ReactNode } from "react"

import { Link } from "@/components/link"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Stamp } from "@/components/stamp"
import { Waking } from "@/components/waking"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { api, type Activity, type Overview, type Pal, type Status } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"
import { count, day, needs, nextRun, say, time, when, type Need } from "@/lib/words"

export function OverviewPage() {
  const { data, error, load } = useLoad<Overview>("overview")
  const run = useAction()
  const home = data?.home
  const status = data?.status
  // Where the setup was left.
  const unfinished = data && !home ? "/welcome" : home && !home.version ? "/home" : null
  useEffect(() => {
    if (unfinished) go(unfinished, "replace")
  }, [unfinished])
  useRepeat(!!status?.running, 10_000, load)

  if (!data || unfinished)
    return (
      <Page title={error ? "Nobody answered the door" : "One moment"}>
        {error ? (
          <div className="flex max-w-prose flex-col items-start gap-5">
            <Problem title="Their home could not be reached">{error.message}</Problem>
            <Button onClick={load}>Try again</Button>
          </div>
        ) : (
          <Waking />
        )}
      </Page>
    )

  const found = needs(data)
  const title = found.length
    ? count(found.length, "thing needs you", "things need you")
    : !status?.pals.length
      ? "Nobody lives here yet"
      : status.running
        ? "Today is being written"
        : "All is well at home"
  const runNow = () =>
    run.act(async () => {
      const answer = await api<{ started: boolean; reason?: string }>("run", {})
      await load()
      if (!answer.started) throw new Error(answer.reason ?? "The run did not start.")
    })
  return (
    <Page title={title}>
      {error && <Problem title="This page could not be brought up to date">{error.message}</Problem>}
      {found.length > 0 && <Needs found={found} />}
      {status && (
        <>
          <section aria-label="Pen pals" className="flex flex-col gap-6">
            {status.pals.map((pal) => (
              <Envelope key={pal.pal} pal={pal} url={home!.url} />
            ))}
            {!status.pals.length && (
              <Empty className="bg-card">
                <EmptyHeader>
                  <EmptyTitle>The house is ready and empty</EmptyTitle>
                  <EmptyDescription>Once a pen pal is born, their letters and days show up here.</EmptyDescription>
                </EmptyHeader>
                <Button onClick={() => go("/mind")}>Carry on with the setup</Button>
              </Empty>
            )}
            {status.pals.length > 0 && status.pals.length < 3 && (
              <Button variant="outline" className="self-start" onClick={() => go("/birth")}>
                Get another pen pal
              </Button>
            )}
          </section>
          <div className="grid items-start gap-x-14 gap-y-10 md:grid-cols-2">
            <div className="flex flex-col gap-10">
              <LastRun status={status} />
              <House status={status} url={home!.url}>
                {run.error && <Problem title="The day was not run">{run.error}</Problem>}
                <Button variant="outline" className="self-start" disabled={run.busy || status.running} onClick={runNow}>
                  {(run.busy || status.running) && <Spinner data-icon="inline-start" aria-hidden="true" />}
                  {status.running ? "Running now" : run.busy ? "Starting" : "Run the day now"}
                </Button>
              </House>
            </div>
            <Recent activity={status.activity ?? []} />
          </div>
        </>
      )}
    </Page>
  )
}

function Needs({ found }: { found: Need[] }) {
  return (
    <ul aria-label="What needs you" className="flex max-w-3xl flex-col gap-3">
      {found.map((need) => (
        <li key={need.text + need.detail} className="flex gap-3">
          <TriangleAlertIcon className="mt-1 size-5 shrink-0 text-destructive" aria-hidden="true" />
          <div className="min-w-0">
            <p className="font-semibold">
              {need.text}
              {need.link && (
                <>
                  .{" "}
                  <Link href={need.link[0]} className="font-normal underline">
                    {need.link[1]}
                  </Link>
                </>
              )}
            </p>
            {need.detail && <p className="break-words text-muted-foreground first-letter:uppercase">{need.detail}</p>}
          </div>
        </li>
      ))}
    </ul>
  )
}

function Envelope({ pal, url }: { pal: Pal; url: string }) {
  const totals = pal.totals
  const figures: [string, number][] = totals
    ? [
        [totals.received === 1 ? "letter received" : "letters received", totals.received],
        ["replied to", totals.replied],
        ["still waiting", totals.waiting],
        [totals.by_email === 1 ? "reply by email" : "replies by email", totals.by_email],
        [totals.by_paper === 1 ? "reply on paper" : "replies on paper", totals.by_paper],
        [totals.diary_entries === 1 ? "diary entry" : "diary entries", totals.diary_entries],
      ]
    : []
  return (
    <article className="flex flex-col-reverse justify-between gap-x-24 gap-y-8 bg-card p-6 shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] sm:flex-row sm:p-8">
      <div className="flex min-w-0 flex-1 flex-col gap-6">
        <div>
          <h2 className="flex flex-wrap items-center gap-3 text-2xl leading-tight font-semibold sm:text-3xl">
            {pal.name}
            {pal.paused && <Badge variant="secondary">Paused</Badge>}
          </h2>
          {pal.place && <p className="text-muted-foreground">{pal.place.name}, {pal.place.country}</p>}
        </div>
        {pal.error && <p>Their letters cannot be shown: {pal.error}.</p>}
        {totals && (
          <>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
              {figures.map(([name, figure]) => (
                <div key={name} className="flex flex-col-reverse">
                  <dt className="leading-snug text-muted-foreground">{name}</dt>
                  <dd className="font-heading text-2xl leading-none font-semibold">{figure}</dd>
                </div>
              ))}
            </dl>
            <p>
              {`${count(pal.days_lived ?? 0, "day")} lived. `}
              {totals.last_in ? `Last letter in ${when(totals.last_in)}. ` : "No letter has come yet. "}
              {totals.last_out ? `Last reply out ${when(totals.last_out)}.` : "No reply has gone out yet."}
            </p>
          </>
        )}
        {pal.page && (
          <p>
            <a className="underline" href={new URL(pal.page, url).href}>
              {pal.name}’s diary
            </a>
          </p>
        )}
      </div>
      {pal.place && <Stamp picture={pal.avatar ? new URL(pal.avatar, url).href : null} name={pal.name} place={pal.place.name} mark={[pal.days_lived ?? 0, pal.days_lived === 1 ? "day" : "days"]} />}
    </article>
  )
}

function Section({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4">
      <h2 id={id} className="text-xl font-semibold">
        {title}
      </h2>
      {children}
    </section>
  )
}

function LastRun({ status }: { status: Status }) {
  const last = status.last_run
  const name = (slug: string | null) => status.pals.find((pal) => pal.pal === slug)?.name
  return (
    <Section title="The last run" id="last-run">
      <p className="text-muted-foreground">
        {!last
          ? "The house has not had its first run yet."
          : last.finished
            ? `Finished ${when(last.finished)}${last.errors ? `, with ${count(last.errors, "error")}` : ""}.`
            : status.running
              ? `Began ${when(last.started)} and is still going.`
              : `Began ${when(last.started)} and stopped half way. The next one picks up where it left off.`}
      </p>
      {!!last?.lines?.length && (
        <ol className="flex flex-col gap-2">
          {last.lines.map((line, i) => (
            <li key={i} className="flex gap-3">
              {line.error ? (
                <TriangleAlertIcon className="mt-1 size-4 shrink-0 text-destructive" aria-label="Failed" />
              ) : (
                <CheckIcon className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              )}
              <span className="min-w-0 break-words">
                {name(line.pal) && <span className="font-semibold">{name(line.pal)}: </span>}
                {line.text}
                {line.error && <span className="block text-destructive">{line.error}</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
    </Section>
  )
}

function House({ status, url, children }: { status: Status; url: string; children: ReactNode }) {
  const paper = status.paper
  return (
    <Section title="The house" id="house">
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3">
        <dt className="text-muted-foreground">Next run expected</dt>
        <dd>{status.last_ping ? `${day(nextRun(status.last_ping)).replace(/^\w+day /, "")}`.concat(`, around ${time(nextRun(status.last_ping))}`) : "Once a day, by itself"}</dd>
        {paper && (
          <>
            <dt className="text-muted-foreground">Paper this month</dt>
            <dd className="flex flex-col gap-2">
              {!paper.enabled && !paper.sent_this_month ? (
                "Off"
              ) : paper.sent_this_month === null ? (
                "Cannot be counted just now"
              ) : (
                <>
                  <span>
                    {paper.sent_this_month} of {count(paper.cap, "reply", "replies")}
                  </span>
                  <Progress value={paper.cap ? Math.min(100, (100 * paper.sent_this_month) / paper.cap) : 100} className="h-1.5 max-w-48" aria-label="Paper replies this month against the cap" />
                </>
              )}
            </dd>
          </>
        )}
        <dt className="text-muted-foreground">Public diary</dt>
        <dd className="min-w-0 break-words">
          <a className="underline" href={url}>
            {new URL(url).host}
          </a>
        </dd>
      </dl>
      {children}
    </Section>
  )
}

const ICONS: Record<string, typeof MailIcon> = {
  arrived: MailIcon,
  read: MailOpenIcon,
  answered: PenLineIcon,
  sent: SendIcon,
  handed: TruckIcon,
  diary: NotebookPenIcon,
  born: SproutIcon,
}

function Recent({ activity }: { activity: Activity[] }) {
  const days: [string, Activity[]][] = []
  for (const one of activity) {
    const name = day(one.at)
    if (days.at(-1)?.[0] === name) days.at(-1)![1].push(one)
    else days.push([name, [one]])
  }
  return (
    <Section title="Recent activity" id="recent">
      {!days.length && <p className="text-muted-foreground">Nothing has happened yet. Letters and diary days will be listed here.</p>}
      {days.map(([name, items]) => (
        <div key={name} className="flex flex-col gap-2">
          <h3 className="font-sans font-semibold">{name}</h3>
          <ul className="flex flex-col gap-2">
            {items.map((one, i) => {
              const Icon = one.kind === "sent" && one.channel === "paper" ? PrinterIcon : (ICONS[one.kind] ?? MailIcon)
              return (
                <li key={i} className="flex gap-3">
                  <Icon className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  <span className="min-w-0 flex-1">{say(one)}</span>
                  <time dateTime={one.at} className="text-muted-foreground">
                    {time(one.at)}
                  </time>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
    </Section>
  )
}
