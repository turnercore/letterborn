import type { Penpal } from "@/lib/api"
import { count } from "@/lib/words"

const date = (at: string | number) => {
  const local = new Date(at)
  return `${local.getFullYear()}-${String(local.getMonth() + 1).padStart(2, "0")}-${String(local.getDate()).padStart(2, "0")}`
}

/** The letters of the last weeks: yours as red stripes above the line, theirs as blue ones below, and a dot for each diary day. */
export function Pulse({ pal }: { pal: Penpal }) {
  const days = Math.min(30, Math.max(14, pal.days_lived))
  const today = new Date()
  const dates = [...Array(days)].map((_, i) => date(new Date(today.getFullYear(), today.getMonth(), today.getDate() - (days - 1 - i)).getTime()))
  const tally = (moments: (string | null | undefined)[]) => {
    const found = new Map<string, number>()
    for (const at of moments) if (at) found.set(date(at), (found.get(date(at)) ?? 0) + 1)
    return found
  }
  const yours = tally(pal.letters.map((one) => one.in?.received))
  const theirs = tally(pal.letters.map((one) => one.out?.sent))
  const written = new Set(pal.diary.map((one) => one.date))
  const total = (found: Map<string, number>) => dates.reduce((sum, one) => sum + (found.get(one) ?? 0), 0)
  const wide = 360 / days
  const stripe = (x: number, y: number) => `M${x - 2.4} ${y + 13}l3.6 -13h3.6l-3.6 13z`
  return (
    <figure className="flex flex-col gap-1">
      <svg viewBox="0 0 360 74" className="w-full" role="img" aria-label={`In the last ${days} days: ${count(total(yours), "letter")} from you, ${count(total(theirs), "letter")} from ${pal.name}`}>
        <path d="M0 37H360" className="stroke-input" strokeWidth="1" />
        {dates.map((day, i) => {
          const x = (i + 0.5) * wide
          return (
            <g key={day}>
              <circle cx={x} cy="37" r={written.has(day) ? 3 : 1.2} className={written.has(day) ? "fill-foreground" : "fill-input"} />
              {[...Array(Math.min(2, yours.get(day) ?? 0))].map((_, n) => (
                <path key={`y${n}`} d={stripe(x - 1, 17 - n * 15)} className="fill-[#b8425a]" />
              ))}
              {[...Array(Math.min(2, theirs.get(day) ?? 0))].map((_, n) => (
                <path key={`t${n}`} d={stripe(x - 1, 44 + n * 15)} className="fill-[#5068b4]" />
              ))}
            </g>
          )
        })}
      </svg>
      <figcaption className="flex flex-wrap justify-between gap-x-5 text-[0.9375rem] text-muted-foreground">
        <span>{days} days</span>
        <span className="flex flex-wrap gap-x-5">
          <Key className="bg-[#b8425a]">from you</Key>
          <Key className="bg-[#5068b4]">from {pal.name}</Key>
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-foreground" aria-hidden="true" />
            diary
          </span>
        </span>
      </figcaption>
    </figure>
  )
}

const Key = ({ className, children }: { className: string; children: React.ReactNode }) => (
  <span className="flex items-center gap-1.5">
    <span className={`h-3 w-1.5 -skew-x-12 ${className}`} aria-hidden="true" />
    {children}
  </span>
)
