import { useState } from "react"

import { Link } from "@/components/link"
import { Pulse } from "@/components/pulse"
import { Stamp } from "@/components/stamp"
import { Badge } from "@/components/ui/badge"
import { picture, type Pal, type Penpal } from "@/lib/api"
import { useLoad } from "@/lib/use-load"
import { plainDate, sealed, when } from "@/lib/words"

/** Their name in their own hand; in type until it has come, or when it cannot be had. */
export function Signature({ name, slug, url, className }: { name: string; slug: string; url: string; className?: string }) {
  const [state, setState] = useState<"waiting" | "here" | "none">("waiting")
  return (
    <>
      {state !== "none" && (
        <img
          src={new URL(`/${slug}/signature.webp`, url).href}
          alt={name}
          className={`${className} ${state === "here" ? "" : "hidden"}`}
          onLoad={() => setState("here")}
          onError={() => setState("none")}
        />
      )}
      {state !== "here" && <span className="block text-4xl leading-tight sm:text-5xl">{name}</span>}
    </>
  )
}

/** The first paragraph that says something, short enough for a card. */
export function snippet(text: string) {
  const start = text.split("\n\n")[0].replace(/\s+/g, " ")
  return start.length < 190 ? start : `${start.slice(0, start.lastIndexOf(" ", 185))}…`
}

/**
 * A pen pal, as the envelope of the last letter they wrote, with the letter coming out of it.
 * shortcut: each card reads all of their letters, worth a short form of `pal show` once there are hundreds.
 */
export function Envelope({ pal, url }: { pal: Pal; url: string }) {
  const { data, error } = useLoad<Penpal>(`penpals/${pal.pal}`)
  const [open, setOpen] = useState(false)
  const latest = data?.letters.findLast((one) => one.out?.pages.length && !sealed(one.out))
  const diary = data?.diary[0]
  const { last_in, last_out } = pal.totals ?? {}
  return (
    <article className="relative grid md:grid-cols-[minmax(0,10fr)_minmax(0,9fr)] md:gap-x-12">
      <div className="relative h-72 overflow-hidden sm:h-96 md:h-auto md:min-h-80" aria-hidden="true">
        {latest && (
          <img
            src={picture(pal.pal, latest.out!.pages[0], latest.out)}
            alt=""
            onLoad={() => setOpen(true)}
            className={`absolute top-3 left-[6%] w-[88%] origin-bottom -rotate-[1.4deg] shadow-[0_1px_5px_rgb(24_34_92/0.28)] transition-transform duration-1000 ease-out ${open ? "" : "translate-y-full"}`}
          />
        )}
      </div>
      <div className="flex flex-col justify-end gap-6 pb-7 max-md:order-last max-md:pt-6 max-md:pb-0">
        {diary ? (
          <blockquote>
            <p className="font-heading text-xl leading-relaxed text-pretty">{snippet(diary.text)}</p>
            <footer className="mt-1 text-muted-foreground">
              {pal.name}’s diary, {plainDate(diary.date)}
            </footer>
          </blockquote>
        ) : (
          <p className="text-muted-foreground">{error ? error.message : data ? "No diary day yet." : ""}</p>
        )}
        {data && <Pulse pal={data} />}
      </div>
      <div className="airmail relative flex min-h-60 justify-between gap-x-24 gap-y-4 p-6 max-sm:flex-col-reverse max-sm:items-end shadow-[0_-2px_5px_rgb(24_34_92/0.1),0_2px_0_var(--border),4px_5px_0_#d5e0f0] sm:p-8 md:col-span-2">
        <div className="flex min-w-0 flex-col justify-end gap-1 max-sm:w-full">
          <h2 className="font-semibold">
            <Link href={`/penpals/${pal.pal}`} className="after:absolute after:inset-0">
              <Signature name={pal.name} slug={pal.pal} url={url} className="mb-1 h-20 max-w-full object-contain object-left sm:h-24" />
            </Link>
          </h2>
          {pal.place && (
            <p className="text-xl leading-snug">
              {pal.place.name}, {pal.place.country}
            </p>
          )}
          <p className="text-muted-foreground">
            {pal.error
              ? `Their letters cannot be shown: ${pal.error}.`
              : pal.totals?.waiting && last_in
                ? `Your letter came ${when(last_in)} and is waiting for a reply.`
                : last_out
                  ? `Last wrote to you ${when(last_out)}.`
                  : "Waiting for your first letter."}
          </p>
          {pal.paused && (
            <Badge variant="secondary" className="mt-1">
              Paused
            </Badge>
          )}
        </div>
        {pal.place && <Stamp picture={pal.avatar ? new URL(pal.avatar, url).href : null} name={pal.name} place={pal.place.name} mark={[pal.days_lived ?? 0, pal.days_lived === 1 ? "day" : "days"]} />}
      </div>
    </article>
  )
}
