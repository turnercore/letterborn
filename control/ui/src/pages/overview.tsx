import { MailIcon, TriangleAlertIcon } from "lucide-react"
import { cn } from "cn"
import { useEffect, type ReactNode } from "react"

import { Envelope } from "@/components/envelope"
import { GoAhead } from "@/components/go-ahead"
import { Happened, More } from "@/components/happened"
import { Link } from "@/components/link"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { PalsMap } from "@/components/pals-map"
import { Waking } from "@/components/waking"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Spinner } from "@/components/ui/spinner"
import { api, type Activity, type Overview, type Status, type Usage } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"
import { count, mail, needs, nextRun, say, when, type Need } from "@/lib/words"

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
        ? status.last_run?.finished && status.held_paper.some((one) => ["release", "sending"].includes(one.status))
          ? "A letter is being posted"
          : status.last_run?.only === "post" && !status.last_run.finished
            ? "The mail is being answered"
            : "Today is being written"
        : "All is well at home"
  const runNow = (only?: "post" | "diary") =>
    run.act(async () => {
      const answer = await api<{ started: boolean; reason?: string }>("run", { only })
      await load()
      if (!answer.started) throw new Error(answer.reason ?? "The run did not start.")
    })
  return (
    <Page title={title}>
      {error && <Problem title="This page could not be brought up to date">{error.message}</Problem>}
      {found.length > 0 && <Needs found={found} load={load} />}
      {status && (
        <>
          <PalsMap pals={status.pals} />
          <section aria-label="Pen pals" className="flex flex-col gap-16">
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
              <Button variant="outline" className="-mt-8 self-start" onClick={() => go("/birth")}>
                Get another pen pal
              </Button>
            )}
          </section>
          <div className="mt-4 grid items-start gap-x-10 gap-y-10 md:grid-cols-3">
            <LastRun status={status}>
              <p className="text-muted-foreground">
                {status.last_ping ? `The next is expected ${when(new Date(nextRun(status.last_ping)).toISOString())}.` : "It runs once a day, by itself."}
              </p>
              {run.error && <Problem title="The run did not start">{run.error}</Problem>}
              <Button variant="outline" className="self-start" disabled={run.busy || status.running} onClick={() => runNow()}>
                {(run.busy || status.running) && <Spinner data-icon="inline-start" aria-hidden="true" />}
                {status.running ? "Running now" : run.busy ? "Starting" : "Run the day now"}
              </Button>
              <div role="group" aria-labelledby="part" className="flex flex-col items-start text-[0.9375rem] text-muted-foreground">
                <p id="part">Or only a part of it:</p>
                <Button variant="link" className="min-h-11 px-0 text-[0.9375rem] underline" disabled={run.busy || status.running} onClick={() => runNow("post")}>
                  Check &amp; answer mail
                </Button>
                <Button variant="link" className="min-h-11 px-0 text-[0.9375rem] underline" disabled={run.busy || status.running} onClick={() => runNow("diary")}>
                  Write today’s diary
                </Button>
              </div>
            </LastRun>
            {status.paper && <Paper paper={status.paper} />}
            <Lately activity={status.activity ?? []} />
            {status.usage && <Tokens usage={status.usage} />}
          </div>
        </>
      )}
    </Page>
  )
}

function Needs({ found, load }: { found: Need[]; load: () => Promise<void> }) {
  const done = async () => {
    await load()
    document.querySelector<HTMLElement>("h1")?.focus() // the button that had it is gone, and the heading says what is left
  }
  const item = (need: Need) => (
    <li key={need.text + need.detail} className="flex gap-3">
      {need.waiting ? <MailIcon className="mt-1 size-5 shrink-0" aria-hidden="true" /> : <TriangleAlertIcon className="mt-1 size-5 shrink-0 text-destructive" aria-hidden="true" />}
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
        {need.waiting && (
          <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-2">
            <GoAhead pal={need.waiting.pal} letter={need.waiting.letter} of={mail(need.waiting.name, need.waiting.letter, need.waiting.proactive)} onDone={done} />
            <Link href={`/penpals/${need.waiting.pal}`} className="underline">
              Look at it first
            </Link>
          </div>
        )}
      </div>
    </li>
  )
  return (
    <section aria-label="What needs you" className="max-w-3xl">
      <ul className="flex flex-col gap-3">{found.slice(0, 2).map(item)}</ul>
      {found.length > 2 && (
        <More name={`${found.length - 2} more`} className="mt-3 ml-8">
          <ul className="flex flex-col gap-3 pt-3">{found.slice(2).map(item)}</ul>
        </More>
      )}
    </section>
  )
}

function Slip({ title, id, className, children }: { title: string; id: string; className?: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className={cn("flex min-w-0 flex-col gap-3 border-t-2 border-foreground pt-4", className)}>
      <h2 id={id} className="text-xl font-semibold">
        {title}
      </h2>
      {children}
    </section>
  )
}

/** How sure the judge was, from 0 to 1. */
const sure = (confidence: number) => `(${Math.round(confidence * 100)}% sure)`

function LastRun({ status, children }: { status: Status; children: ReactNode }) {
  const last = status.last_run
  const lines = last?.lines ?? []
  const name = (slug: string | null) => status.pals.find((pal) => pal.pal === slug)?.name
  return (
    <Slip title="The last run" id="last-run">
      <p>
        {last?.only && (last.only === "post" ? "Only the mail. " : "Only the diary. ")}
        {!last
          ? "The house has not had its first run yet."
          : last.finished
            ? `Finished ${when(last.finished)}${last.errors ? `, with ${count(last.errors, "error")}` : ""}.`
            : status.running
              ? `Began ${when(last.started)} and is still going.`
              : `Began ${when(last.started)} and stopped half way. The next one picks up where it left off.`}
      </p>
      {lines.length > 0 && (
        <>
          <div className="flex flex-wrap gap-1" aria-hidden="true">
            {lines.map((line, i) => (
              <span key={i} className={`h-5 w-1.5 -skew-x-12 ${line.error ? "bg-[#b8425a]" : "bg-[#5068b4]"}`} />
            ))}
          </div>
          <More name={`The ${count(lines.length, "step")}`}>
            <ol className="flex flex-col gap-2 pt-2">
              {lines.map((line, i) => (
                <li key={i} className="break-words">
                  {name(line.pal) && <span className="font-semibold">{name(line.pal)}: </span>}
                  {line.text}
                  {typeof line.confidence === "number" && <span className="text-muted-foreground"> {sure(line.confidence)}</span>}
                  {line.error && <span className="block text-destructive">{line.error}</span>}
                </li>
              ))}
            </ol>
          </More>
        </>
      )}
      {children}
    </Slip>
  )
}

const STAMPS = 24

function Paper({ paper }: { paper: NonNullable<Status["paper"]> }) {
  const sent = paper.sent_this_month
  return (
    <Slip title="Paper this month" id="paper">
      <p>
        {!paper.enabled && !sent ? "Letters on paper are off." : sent === null ? "Cannot be counted just now." : `${sent} of ${count(paper.cap, "letter")} posted.`}
      </p>
      {(paper.enabled || !!sent) && sent !== null && paper.cap <= STAMPS && (
        <div className="flex flex-wrap gap-1.5" aria-hidden="true">
          {[...Array(Math.max(paper.cap, sent))].map((_, i) =>
            i < sent ? (
              <span key={i} className="h-9 w-7 border-3 border-dotted border-card bg-[#5068b4]" />
            ) : (
              <span key={i} className="h-9 w-7 border border-dashed border-input" />
            ),
          )}
        </div>
      )}
    </Slip>
  )
}

function Lately({ activity }: { activity: Activity[] }) {
  return (
    <Slip title="Lately" id="lately">
      {activity.length ? (
        <>
          <p>
            {say(activity[0])}, {when(activity[0].at)}.
          </p>
          {activity.length > 1 && (
            <More name="Everything lately">
              <Happened activity={activity} />
            </More>
          )}
        </>
      ) : (
        <p>Letters and diary days will be listed here.</p>
      )}
    </Slip>
  )
}

const KINDS: [keyof Usage, string][] = [
  ["input", "Input"],
  ["cache_read", "Cached read"],
  ["output", "Output"],
  ["reasoning", "Thinking"],
  ["images", "Portraits"],
  ["calls", "Calls"],
]
const SPANS = [
  ["last_run", "Last run"],
  ["month", "This month"],
  ["total", "In all"],
] as const

function Tokens({ usage }: { usage: NonNullable<Status["usage"]> }) {
  const number = (value: number | null | undefined) => value == null ? "–" : value.toLocaleString("en")
  const last = usage.last_run
  return (
    <Slip title="Token usage" id="tokens" className="md:col-span-3">
      <p>{!last ? "There has been no run to count yet." : last.output || last.calls === 0 ? `The last run wrote ${number(last.output)} tokens.` : "The providers did not count the last run."}</p>
      {(last || usage.month || usage.total) && (
        <More name="By kind">
          <div className="overflow-x-auto">
            <table className="mt-2 w-full max-w-2xl text-sm tabular-nums sm:text-base">
              <caption className="sr-only">Token usage by kind</caption>
              <thead>
                <tr>
                  <th scope="col">
                    <span className="sr-only">Kind</span>
                  </th>
                  {SPANS.map(([key, title]) => (
                    <th key={key} scope="col" className="py-2 pl-2 text-right font-semibold">
                      {title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {KINDS.map(([kind, title]) => (
                  <tr key={kind} className="border-t border-input">
                    <th scope="row" className="py-2 text-left font-normal">
                      {title}
                    </th>
                    {SPANS.map(([key]) => (
                      <td key={key} className="py-2 pl-2 text-right">
                        {number(usage[key]?.[kind])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 max-w-prose text-muted-foreground">As the providers counted them. Cached read is input they still had from before. Portraits are pictures, and calls are questions asked; the rest are tokens. A 0 can also mean that the provider does not say.</p>
        </More>
      )}
    </Slip>
  )
}
