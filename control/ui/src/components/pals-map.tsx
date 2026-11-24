import land from "world-atlas/land-110m.json?url"
import { useEffect, useState } from "react"

import { useWorld } from "@/components/world-map"
import type { Pal } from "@/lib/api"
import { dusk } from "@/lib/sun"

// Degrees, from 80 N to 57 S: nobody lives beyond.
const [WIDTH, NORTH, HEIGHT] = [360, 80, 137]

const here = (zone: string, now: Date) =>
  new Intl.DateTimeFormat("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: zone }).format(now).replace(",", "")

/** Where they all are and what time it is there, with night where it is night. */
export function PalsMap({ pals }: { pals: Pal[] }) {
  const { world } = useWorld(land)
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 10_000)
    return () => window.clearInterval(timer)
  }, [])
  const placed = pals.flatMap((pal) => (pal.place?.timezone ? [{ ...pal, place: pal.place }] : []))
  if (!placed.length) return null
  const { line, darkPole } = dusk(now)
  const xy = ([lon, lat]: number[]) => `${(lon + 180).toFixed(1)},${(84 - lat).toFixed(1)}`
  return (
    <section aria-label="Where they are" className="grid items-center gap-x-12 gap-y-5 md:grid-cols-[minmax(0,9fr)_minmax(0,10fr)]">
      <ul className="flex flex-col gap-4">
        {placed.map(({ pal, name, place }) => (
          <li key={pal} className="flex flex-wrap items-baseline gap-x-4">
            <time className="w-32 shrink-0 font-heading text-2xl tabular-nums">{here(place.timezone, now)}</time>
            <span className="min-w-0">
              <span className="font-semibold">{name}</span>, {place.name}
            </span>
          </li>
        ))}
      </ul>
      <div className="relative overflow-hidden bg-card shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0]" style={{ aspectRatio: `${WIDTH} / ${HEIGHT}` }} aria-hidden="true">
        <svg viewBox={`0 ${84 - NORTH} ${WIDTH} ${HEIGHT}`} className="absolute inset-0 size-full">
          {world && (
            <>
              <path d={world.land} className="fill-[#c3d2ea]" />
              <path d={`M${line.map(xy).join("L")}L${xy([180, darkPole])}L${xy([-180, darkPole])}Z`} className="fill-foreground/15" />
            </>
          )}
        </svg>
        {placed.map(({ pal, name, place }) => {
          const x = (place.lon + 180) / WIDTH
          // Their name goes to the right, unless there is no room or somebody lives close by on that side.
          const left = x > 0.75 || (x > 0.25 && placed.some((other) => other.pal !== pal && other.place.lon > place.lon && other.place.lon - place.lon < 60 && Math.abs(other.place.lat - place.lat) < 25))
          return (
            <div key={pal} className="absolute" style={{ left: `${x * 100}%`, top: `${((NORTH - place.lat) / HEIGHT) * 100}%` }}>
              <span className="absolute -top-2.5 -left-2.5 size-5 rounded-full border-2 border-destructive" />
              <span className="absolute -top-1 -left-1 size-2 rounded-full bg-destructive" />
              <span className={`absolute -top-2.5 ${left ? "right-3.5" : "left-3.5"} bg-card/80 px-1 text-[0.9375rem] leading-tight font-semibold whitespace-nowrap`}>
                {name}
              </span>
            </div>
          )
        })}
      </div>
    </section>
  )
}
