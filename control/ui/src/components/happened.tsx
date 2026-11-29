import { MailIcon, MailOpenIcon, NotebookPenIcon, PenLineIcon, PrinterIcon, SendIcon, SproutIcon, TruckIcon } from "lucide-react"
import type { ReactNode } from "react"

import type { Activity } from "@/lib/api"
import { day, say, time } from "@/lib/words"

/** Something to open for those who want to see it all. */
export function More({ name, className, open, children }: { name: string; className?: string; open?: boolean; children: ReactNode }) {
  return (
    <details className={className} open={open}>
      <summary className="w-fit cursor-pointer rounded-sm py-1 underline underline-offset-4 marker:text-muted-foreground">{name}</summary>
      {children}
    </details>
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

/** What happened, day by day, newest first. */
export function Happened({ activity }: { activity: Activity[] }) {
  const days: [string, Activity[]][] = []
  for (const one of activity) {
    const name = day(one.at)
    if (days.at(-1)?.[0] === name) days.at(-1)![1].push(one)
    else days.push([name, [one]])
  }
  return (
    <div className="flex flex-col gap-4 pt-2">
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
    </div>
  )
}
