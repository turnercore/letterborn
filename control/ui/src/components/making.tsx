import { useEffect, useState } from "react"

import { Spinner } from "@/components/ui/spinner"

// Letters that nobody can read yet, one path for each line of the sheet.
const WRITING = [
  "M40 62c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -1.8 11.0 -9.0 5.0 -9c-5.5 0 -5.0 9 6.6 9c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -2.8 13.0 -14.0 5.9 -14c-6.5 0 -5.9 14 7.8 14c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -4.4 11.0 -22.0 5.0 -22c-5.5 0 -5.0 22 6.6 22c9.8 -4.8 14.0 -24.0 6.3 -24c-7.0 0 -6.3 24 8.4 24c9.1 -1.8 13.0 -9.0 5.9 -9c-6.5 0 -5.9 9 7.8 9c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9",
  "M40 98c7.7 -2.8 11.0 -14.0 5.0 -14c-5.5 0 -5.0 14 6.6 14c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -4.4 13.0 -22.0 5.9 -22c-6.5 0 -5.9 22 7.8 22c8.4 -4.8 12.0 -24.0 5.4 -24c-6.0 0 -5.4 24 7.2 24c7.7 -1.8 11.0 -9.0 5.0 -9c-5.5 0 -5.0 9 6.6 9c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 2.8 13.0 14.0 5.9 14c-6.5 0 -5.9 -14 7.8 -14c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -2.0 11.0 -10.0 5.0 -10c-5.5 0 -5.0 10 6.6 10c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -1.8 13.0 -9.0 5.9 -9c-6.5 0 -5.9 9 7.8 9c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -2.8 11.0 -14.0 5.0 -14c-5.5 0 -5.0 14 6.6 14c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -4.4 13.0 -22.0 5.9 -22c-6.5 0 -5.9 22 7.8 22c8.4 -4.8 12.0 -24.0 5.4 -24c-6.0 0 -5.4 24 7.2 24c7.7 -1.8 11.0 -9.0 5.0 -9c-5.5 0 -5.0 9 6.6 9c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9",
  "M40 134c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -4.4 11.0 -22.0 5.0 -22c-5.5 0 -5.0 22 6.6 22c9.8 -4.8 14.0 -24.0 6.3 -24c-7.0 0 -6.3 24 8.4 24c9.1 -1.8 13.0 -9.0 5.9 -9c-6.5 0 -5.9 9 7.8 9c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 2.8 11.0 14.0 5.0 14c-5.5 0 -5.0 -14 6.6 -14c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -2.0 13.0 -10.0 5.9 -10c-6.5 0 -5.9 10 7.8 10c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -1.8 11.0 -9.0 5.0 -9c-5.5 0 -5.0 9 6.6 9c9.8 -1.8 14.0 -9.0 6.3 -9c-7.0 0 -6.3 9 8.4 9c9.1 -2.8 13.0 -14.0 5.9 -14c-6.5 0 -5.9 14 7.8 14c8.4 -1.8 12.0 -9.0 5.4 -9c-6.0 0 -5.4 9 7.2 9c7.7 -4.4 11.0 -22.0 5.0 -22c-5.5 0 -5.0 22 6.6 22c9.8 -4.8 14.0 -24.0 6.3 -24c-7.0 0 -6.3 24 8.4 24",
]

/** A letter that writes itself, while somebody is being made. */
export function Writing() {
  return (
    <div className="relative aspect-[16/11] w-full max-w-sm rotate-[-1.5deg]" aria-hidden="true">
      <div className="airmail absolute inset-0 drop-shadow-[0_2px_6px_rgb(24_34_92/0.18)]" />
      <svg viewBox="0 0 320 220" className="writing absolute inset-0 size-full text-foreground" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
        {[62, 98, 134, 170].map((y) => (
          <path key={y} d={`M32 ${y + 4}H288`} className="stroke-border" strokeWidth="1" />
        ))}
        {WRITING.map((d) => (
          <path key={d} d={d} pathLength="1" strokeWidth="2.2" />
        ))}
      </svg>
    </div>
  )
}

/** Says one line after another. A screen reader hears only what is being waited for. */
export function Murmur({ lines, waiting }: { lines: string[]; waiting: string }) {
  const [said, setSaid] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setSaid((now) => now + 1), 3200)
    return () => window.clearInterval(timer)
  }, [])
  // New lines begin at their first.
  const first = lines[0]
  useEffect(() => setSaid(0), [first])
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <p key={`${first}${said}`} className="min-h-[2.6em] animate-in font-heading text-2xl leading-tight font-semibold text-balance duration-700 fade-in slide-in-from-bottom-1 sm:text-3xl" aria-hidden="true">
        {lines[said % lines.length]}
      </p>
      <p role="status" className="flex items-center gap-3 text-muted-foreground">
        <Spinner aria-hidden="true" />
        {waiting}
      </p>
    </div>
  )
}
