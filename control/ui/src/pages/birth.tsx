import { CheckIcon, InfoIcon, SearchIcon, ShuffleIcon } from "lucide-react"
import { useCallback, useEffect, useState, type FormEvent } from "react"

import { Murmur, Writing } from "@/components/making"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Stamp } from "@/components/stamp"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { Waking } from "@/components/waking"
import { WorldMap } from "@/components/world-map"
import { api, type Birth, type Candidate, type Overview, type Place } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"

const KEPT = "candidate"
const BIRTH = "birth"

const LINES = [
  "Finding a place to live…",
  "Living a life…",
  "Getting divorced…",
  "Picking a wardrobe…",
  "Learning to swim, a little late…",
  "Losing a library book…",
  "Deciding about sugar in tea…",
  "Practising a signature…",
  "Choosing between two pens…",
]

// For a button with a name in it, which can be longer than a phone is wide.
const LONG = "h-auto min-h-10 max-w-full py-1.5 whitespace-normal"

const town = (place: Place) => `${place.name}, ${place.country}`

export function BirthPage() {
  const { data, error, load } = useLoad<Overview>("overview")
  // Survives a reload, so that the person on the card is not lost.
  const [candidate, setCandidate] = useState(() => sessionStorage.getItem(KEPT))
  const [place, setPlace] = useState<Place | null>(null)
  const [portrait, setPortrait] = useState(true)
  const [born, setBorn] = useState<string | null>(null)
  const [known, setKnown] = useState(false)
  const [first, setFirst] = useState(false)
  const keep = (id: string | null) => {
    if (id) sessionStorage.setItem(KEPT, id)
    else sessionStorage.removeItem(KEPT)
    setCandidate(id)
  }
  // So does a birth that is over before the page is looked at again.
  const follow = (birth: string | null) => {
    if (birth) sessionStorage.setItem(BIRTH, birth)
    else sessionStorage.removeItem(BIRTH)
    setBorn(birth)
  }
  useEffect(() => {
    if (!data || known) return
    const begun = sessionStorage.getItem(BIRTH)
    const births = data.status?.births ?? []
    const going = births.find((birth) => birth.birth === begun) ?? births.findLast((birth) => !birth.finished && !birth.error)
    if (going) setBorn(going.birth)
    setFirst(!data.status?.pals.length)
    setKnown(true)
  }, [data, known])

  const step = first && <p className="-mb-6 text-muted-foreground">Step 6 of 7</p>
  if (!data || !known)
    return (
      <Page title="Who will it be?">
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
  return (
    <>
      {step}
      {born ? (
        <Progress
          key="birth"
          id={born}
          data={data}
          problem={error?.message ?? data.problem}
          load={load}
          over={() => follow(null)}
          done={() => {
            follow(null)
            keep(null)
          }}
        />
      ) : candidate ? (
        <Meet
          key={candidate}
          id={candidate}
          url={data.home?.url ?? ""}
          paint={portrait}
          again={(id) => keep(id)}
          elsewhere={(where) => {
            setPlace(where)
            keep(null)
          }}
          picked={follow}
        />
      ) : (
        <Choose key="place" place={place} setPlace={setPlace} portrait={portrait} setPortrait={setPortrait} chosen={keep} />
      )}
    </>
  )
}

type ChooseProps = {
  place: Place | null
  setPlace: (place: Place | null) => void
  portrait: boolean
  setPortrait: (paint: boolean) => void
  chosen: (candidate: string) => void
}

function Choose({ place, setPlace, portrait, setPortrait, chosen }: ChooseProps) {
  const look = useAction()
  const make = useAction()
  const [query, setQuery] = useState("")
  const [found, setFound] = useState<Place[] | null>(null)
  const find = (where: object) =>
    look.act(async () => {
      setFound(null)
      setPlace(await api<Place>("place", where))
    })
  const search = (event: FormEvent) => {
    event.preventDefault()
    look.act(async () => setFound((await api<{ places: Place[] }>(`places?q=${encodeURIComponent(query)}`)).places))
  }
  const [now, today] = (place?.weather ?? "").split("; ")
  return (
    <Page title="Where in the world?">
      <div className="flex flex-col gap-5">
        <p className="max-w-prose">Click anywhere on the map and somebody will live there, with that town’s weather, news and time of day.</p>
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <form className="relative flex w-full max-w-md gap-2" role="search" onSubmit={search}>
            <Input aria-label="Search for a town" placeholder="Search for a town" required value={query} onChange={(event) => setQuery(event.target.value)} />
            <Button type="submit" variant="outline" disabled={look.busy}>
              <SearchIcon data-icon="inline-start" />
              Search
            </Button>
          </form>
          <Button variant="outline" disabled={look.busy} onClick={() => find({})}>
            <ShuffleIcon data-icon="inline-start" />
            Anywhere
          </Button>
        </div>
        {found && (
          <div role="status">
            {found.length ? (
              <ul className="flex flex-wrap gap-2" aria-label="Towns found">
                {found.map((one) => (
                  <li key={one.id}>
                    <Button variant="secondary" className={LONG} onClick={() => find({ id: one.id })}>
                      {town(one)}
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p>No town of that name was found. Try its local spelling, or click on the map.</p>
            )}
          </div>
        )}
        {look.error && <Problem title="That place could not be found">{look.error}</Problem>}
        <WorldMap pin={place} onPick={(lat, lon) => find({ lat, lon })} />
        <div className="flex min-h-36 flex-wrap items-start justify-between gap-x-10 gap-y-6">
          <div role="status" className="min-w-0 flex-1 basis-80">
            {look.busy ? (
              <p className="flex items-center gap-3 text-muted-foreground">
                <Spinner aria-hidden="true" />
                Looking it up
              </p>
            ) : (
              place && (
                <>
                  <h2 className="text-2xl leading-tight font-semibold">{town(place)}</h2>
                  {place.local_time && <p>It is {place.local_time.slice(11, 16)} there.</p>}
                  {now && <p className="first-letter:uppercase">{now}.</p>}
                  {today && <p className="text-muted-foreground first-letter:uppercase">{today}.</p>}
                </>
              )
            )}
          </div>
          {place && (
            <div className="flex flex-col items-start gap-4">
              <Field orientation="horizontal" className="w-auto">
                <Switch id="portrait" checked={portrait} onCheckedChange={setPortrait} />
                <FieldLabel htmlFor="portrait">Paint a portrait</FieldLabel>
                <TooltipProvider>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button type="button" className="rounded-full p-1 text-muted-foreground" aria-label="About the portrait">
                        <InfoIcon className="size-5" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>It is faster without one. This cannot be changed later: their signature stands in for it.</TooltipContent>
                  </Tooltip>
                </TooltipProvider>
              </Field>
              {make.error && <Problem>{make.error}</Problem>}
              <Button
                className={LONG}
                disabled={look.busy || make.busy}
                onClick={() => make.act(async () => chosen((await api<Candidate>("candidates", { place: { id: place.id }, portrait })).candidate))}
              >
                {make.busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
                Meet somebody from {place.name}
              </Button>
            </div>
          )}
        </div>
      </div>
    </Page>
  )
}

type MeetProps = { id: string; url: string; paint: boolean; again: (candidate: string) => void; elsewhere: (place: Place | null) => void; picked: (birth: string) => void }

function Meet({ id, url, paint, again, elsewhere, picked }: MeetProps) {
  const { data, error, load } = useLoad<Candidate>(`candidates/${id}`)
  const { busy, error: refused, act } = useAction()
  const [doing, setDoing] = useState("")
  useRepeat(!data || data.state === "working", 2500, load)
  const gone = error && !data && error.status === 404
  const reroll = () => {
    setDoing("reroll")
    act(async () => again((await api<Candidate>("candidates", { place: { id: data!.place.id }, portrait: paint })).candidate))
  }
  const pick = () => {
    setDoing("pick")
    act(async () => picked((await api<{ birth: string }>(`candidates/${id}/pick`, {})).birth))
  }

  if (gone)
    return (
      <Page title="They have moved on">
        <div className="flex max-w-prose flex-col items-start gap-5">
          <Problem title="This person cannot be shown">{error.message}</Problem>
          <Button onClick={() => elsewhere(null)}>Choose a place</Button>
        </div>
      </Page>
    )
  if (!data || data.state === "working")
    return (
      <Page title={data ? `Somebody in ${data.place.name}` : "One moment"}>
        {error && <Problem title="The last look failed; trying again">{error.message}</Problem>}
        {data && (
          <div className="grid items-center gap-x-16 gap-y-10 py-4 md:grid-cols-2 md:py-12">
            <Writing />
            <Murmur
              lines={data.person && data.lines.length ? data.lines : LINES}
              waiting={data.person ? "Painting their portrait" : `Thinking of somebody who could live in ${data.place.name}`}
            />
          </div>
        )}
      </Page>
    )
  const { place, person, portrait } = data
  if (data.state === "failed" || !person)
    return (
      <Page title="Nobody came to mind">
        <div className="flex max-w-prose flex-col items-start gap-5">
          <Problem>{data.error ?? "It stopped half way."}</Problem>
          {refused && <Problem>{refused}</Problem>}
          <div className="flex flex-wrap gap-3">
            <Button className={LONG} disabled={busy} onClick={reroll}>
              Try again in {place.name}
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => elsewhere(place)}>
              Another place
            </Button>
          </div>
        </div>
      </Page>
    )
  return (
    <Page title={`Somebody in ${place.name}`}>
      <article className="flex animate-in flex-col-reverse justify-between gap-x-16 gap-y-10 bg-card p-6 shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] duration-700 fade-in slide-in-from-bottom-3 sm:p-10 md:flex-row">
        <div className="flex min-w-0 flex-1 flex-col justify-center gap-5">
          <div>
            <h2 className="text-4xl leading-tight font-semibold sm:text-5xl">{person.name}</h2>
            <p className="mt-1 text-muted-foreground">{town(place)}</p>
          </div>
          <p className="text-xl leading-snug">
            {person.age}, {person.work}
          </p>
          <p className="max-w-prose text-xl leading-snug">{person.line}</p>
        </div>
        <div className="self-center md:pr-4" role="img" aria-label={portrait ? `A portrait of ${person.name}, with their signature` : `${person.name}’s signature`}>
          <Stamp large picture={portrait ?? person.signature} signed={portrait ? person.signature : undefined} plain={!portrait} name={person.name} place={place.name} mark={[person.age, "years"]} />
        </div>
      </article>
      <div className="flex flex-col gap-5">
        <p className="max-w-prose">
          {person.name} will keep a diary that anybody can read, at <span className="break-words">{url.replace("https://", "")}</span>. It may quote your letters and repeat what you say in
          them.
        </p>
        {refused && <Problem>{refused}</Problem>}
        <div className="flex flex-wrap gap-3">
          <Button disabled={busy} onClick={pick}>
            {busy && doing === "pick" && <Spinner data-icon="inline-start" aria-hidden="true" />}
            Pick {person.name}
          </Button>
          <Button variant="outline" className={LONG} disabled={busy} onClick={reroll}>
            {busy && doing === "reroll" ? <Spinner data-icon="inline-start" aria-hidden="true" /> : <ShuffleIcon data-icon="inline-start" />}
            Someone else in {place.name}
          </Button>
          <Button variant="ghost" disabled={busy} onClick={() => elsewhere(place)}>
            Another place
          </Button>
        </div>
        <p className="text-muted-foreground">Nothing is sent or published until you pick somebody.</p>
      </div>
    </Page>
  )
}

const STEPS: [string, string][] = [
  ["soul", "Coming to life"],
  ["weather", "Looking out of the window"],
  ["gossip", "Catching up on the town’s talk"],
  ["map", "Learning the way to the post office"],
  ["avatar", "Having their picture framed"],
  ["first day", "Living a first day"],
  ["intro letter", "Writing to you"],
  ["first diary entry", "Opening a diary"],
  ["send", "Sending the letter"],
  ["public pages", "Putting the diary online"],
]

type ProgressProps = { id: string; data: Overview; problem: string | null; load: () => Promise<void>; over: () => void; done: () => void }

function Progress({ id, data, problem, load, over, done }: ProgressProps) {
  const birth: Birth | undefined = data.status?.births.find((one) => one.birth === id)
  const born = !!birth?.finished && !birth.error
  useRepeat(!born && !birth?.error, 3000, load)
  const leave = useCallback(() => {
    done()
    go("/letter")
  }, [done])
  useEffect(() => {
    if (!born) return
    const timer = window.setTimeout(leave, 1500)
    return () => window.clearTimeout(timer)
  }, [born, leave])
  if (birth?.error)
    return (
      <Page title="The birth did not finish">
        <div className="flex max-w-prose flex-col items-start gap-5">
          <Problem>{birth.error}</Problem>
          <Button onClick={over}>Back</Button>
        </div>
      </Page>
    )
  const at = born ? STEPS.length : Math.max(0, STEPS.findIndex(([name]) => name === birth?.step))
  const name = birth?.name
  return (
    <Page title={born ? `${name ?? "They"} came to life` : name ? `${name} is being born` : "Somebody is being born"}>
      <div className="grid items-center gap-x-16 gap-y-10 py-4 md:grid-cols-2 md:py-8">
        <Writing />
        <div className="flex flex-col gap-5">
          {problem && !born && <Problem title="The last look failed; trying again">{problem}</Problem>}
          <ol className="flex flex-col gap-2">
            {STEPS.map(([key, text], i) => (
              <li key={key} className={i > at ? "flex items-center gap-3 text-muted-foreground" : "flex items-center gap-3"} aria-current={i === at ? "step" : undefined}>
                <span className="grid size-5 shrink-0 place-items-center">
                  {i < at ? <CheckIcon className="size-5" aria-label="Done" /> : i === at ? <Spinner aria-hidden="true" /> : <span className="size-1.5 rounded-full bg-input" />}
                </span>
                <span className={i === at ? "font-semibold" : undefined}>{text}</span>
              </li>
            ))}
          </ol>
          <p role="status" className="text-muted-foreground">
            {born ? "The first letter is ready." : "This takes a few minutes. You can close this page; it goes on without you."}
          </p>
        </div>
      </div>
    </Page>
  )
}
