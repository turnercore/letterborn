import type { Activity, Judged, Letter, Overview, Settings, Waiting } from "@/lib/api"

const DAY = 24 * 60 * 60 * 1000

const format = (options: Intl.DateTimeFormatOptions) => {
  const formatter = new Intl.DateTimeFormat("en-GB", options)
  return (at: string | number) => formatter.format(new Date(at))
}
export const time = format({ hour: "2-digit", minute: "2-digit" })
const longDay = format({ weekday: "long", day: "numeric", month: "long" })
// A pen pal's own date, which has no time in it and must not shift with the reader's zone.
export const plainDate = format({ day: "numeric", month: "long", timeZone: "UTC" })

export function day(at: string | number, now = Date.now()) {
  const midnight = (moment: number) => new Date(moment).setHours(0, 0, 0, 0)
  const ago = Math.round((midnight(now) - midnight(new Date(at).getTime())) / DAY)
  return ago === 0 ? "Today" : ago === 1 ? "Yesterday" : longDay(at)
}

export const when = (at: string) => `${day(at).replace("Today", "today").replace("Yesterday", "yesterday")} at ${time(at)}`
export const SUBSCRIPTIONS = [
  ["claude", "Claude", "Your Claude subscription"],
  ["codex", "ChatGPT", "Your ChatGPT subscription, through Codex"],
]
export const KEYS = [
  ["openrouter", "OpenRouter", "One key for the models of many makers", "openrouter.ai/settings/keys"],
  ["openai", "OpenAI", "A key from OpenAI, apart from a ChatGPT subscription", "platform.openai.com/api-keys"],
  ["gemini", "Gemini", "A key from Google AI Studio", "aistudio.google.com/apikey"],
  ["deepseek", "DeepSeek", "A key from DeepSeek, which writes but does not paint", "platform.deepseek.com/api_keys"],
  ["ollama", "Ollama Cloud", "A key from Ollama, whose open models write but do not paint", "ollama.com/settings/keys"],
]
export const PROVIDERS = [...SUBSCRIPTIONS, ...KEYS]
export const PAINTERS = [
  ["gemini", "Nano Banana", "Google’s painter, with a Gemini key"],
  ["openrouter", "Nano Banana, through OpenRouter", "The same painter, with an OpenRouter key"],
  ["openai", "OpenAI", "With an OpenAI key"],
  ["codex", "ChatGPT", "With your ChatGPT subscription, through Codex"],
]
/** Who has to be told not to paint. */
export const SIGNATURE = "none"
export const paints = (name: string) => PAINTERS.some(([painter]) => painter === name)

/** Whether it has the key it needs, if it needs one. */
export const hasKey = (settings: Settings, name: string) =>
  name === "openrouter" ? !!settings.provider.base_url : !KEYS.some(([key]) => key === name) || !!settings[name as "openai" | "gemini" | "deepseek" | "ollama"]?.connector

/** Who paints until somebody is chosen: "" is the writer, or else the only one whose key is there. */
export function painter(settings: Settings, writer: string) {
  const found = KEYS.map(([name]) => name).filter((name) => paints(name) && hasKey(settings, name))
  return settings.portrait?.provider || (!paints(writer) && found.length === 1 ? found[0] : "")
}

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
/** "letter 3"; number 0000 is the pen pal's own first letter. */
export const letter = (number: string) => (Number(number) ? `letter ${Number(number)}` : "the first letter")

/** What goes out: their answer, the letter they begin with, or one they wrote of their own accord. */
export const mail = (who: string, number: string, proactive?: boolean) =>
  proactive ? `${who}’s unprompted letter` : Number(number) ? `${who}’s reply to ${letter(number)}` : `${who}’s first letter`

/** A letter that is better opened when it comes by post, or that never will. */
export const sealed = (out: NonNullable<Letter["out"]>) => ["waiting", "sending", "discarded"].includes(out.status) || !!out.choices?.includes("discard")

/** Fly starts the ping once a day, at about the same minute. */
export function nextRun(lastPing: string, now = Date.now()) {
  const last = new Date(lastPing).getTime()
  return last + Math.max(1, Math.ceil((now - last) / DAY)) * DAY
}

export const judged = ({ answer, confidence, sure, then }: Judged) =>
  `Jev: ${answer}, ${Math.round(confidence * 100)}% sure${sure ? "" : `, not enough${then ? `; the writer decided ${then}` : ""}`}`

export function say({ kind, name, letter: number, channel, date, to_name, proactive }: Activity) {
  const who = name ?? "A pen pal"
  const which = number ? letter(number) : "a letter"
  const reply = mail(who, number ?? "0", proactive)
  switch (kind) {
    case "arrived":
      return name ? `A letter came for ${name}${channel === "paper" ? ", on paper" : channel === "box" ? ", as a photo" : channel ? `, by ${channel}` : ""}` : "A letter came that names nobody here"
    case "read":
      return `${who} read ${which}`
    case "answered":
      return number && !Number(number) ? `${who} wrote the first letter` : `${who} answered ${which}`
    case "sent":
      return channel === "paper" ? `${reply} went to the printer` : `${reply} went out by email`
    case "handed":
      return `${reply} was handed to the post`
    case "diary":
      return `${who} wrote the diary${date ? ` for ${plainDate(date)}` : ""}`
    case "note":
      return `${who} wrote ${to_name ?? "another pen pal"} a note`
    case "born":
      return `${who} came to life`
    default:
      return `${who}: ${kind}`
  }
}

export type Need = { text: string; detail?: string | null; link?: [string, string]; waiting?: Waiting & { name: string } }

/** What the owner has to look at, most urgent first. */
export function needs({ home, version, status, problem }: Overview, now = Date.now()): Need[] {
  const found: Need[] = []
  const name = (slug: string) => status?.pals.find((pal) => pal.pal === slug)?.name ?? slug
  if (home?.failed) found.push({ text: "The last update of their home did not finish", link: ["/home", "See why"] })
  else if (home && !home.installing && home.version !== version)
    found.push({ text: "Their home is on an older version", link: ["/home", "Update it"] })
  if (home && !home.public) found.push({ text: "The diary cannot be seen by anybody else", link: ["/home", "Repair it"] })
  if (status?.pals.length && status.owner && !status.owner.email_confirmed)
    found.push({ text: "Your email address is not confirmed", detail: "Nobody here answers you until it is.", link: ["/letter", "Enter the code"] })
  if (problem) found.push({ text: "The status could not be read", detail: problem })
  if (!status) return found
  for (const pal of status.pals) {
    if (pal.error) found.push({ text: `${pal.name}’s letters cannot be shown`, detail: pal.error })
    for (const one of pal.problems ?? []) found.push({ text: `${pal.name} had trouble with ${letter(one.letter)}`, detail: one.error })
  }
  for (const one of status.waiting ?? [])
    found.push({
      text: `${mail(name(one.pal), one.letter, one.proactive)} is ready to be posted`,
      detail: `${count(one.pages.length, "page")} on paper, which costs postage. It waits until you say so.`,
      waiting: { ...one, name: name(one.pal) },
    })
  for (const [channel, items] of [["on paper", status.held_paper], ["by email", status.unsent_email]] as const)
    for (const one of items)
      if (!(one.status === "release" && !one.reason) && !(one.status === "sending" && status.running)) // on its way
        found.push({
          text: `${mail(name(one.pal), one.letter, one.proactive)}, ${channel}, ${one.status === "failed" ? "could not be sent" : "has not been sent"}`,
          detail: one.reason,
          link: [`/penpals/${one.pal}`, "Look at it"],
        })
  if (status.unsorted.length)
    found.push({ text: `${count(status.unsorted.length, "letter names", "letters name")} nobody who lives here`, detail: "They are kept, unanswered, until you say who they are for.", link: ["/unsorted", "Sort them"] })
  for (const birth of status.births)
    if (birth.error && now - new Date(birth.started).getTime() < 3 * DAY) found.push({ text: `${birth.name ?? "A pen pal"} could not be brought to life`, detail: birth.error })
  if (status.last_run?.errors) found.push({ text: `The last run had ${count(status.last_run.errors, "error")}`, link: ["#last-run", "See what it did"] })
  if (status.last_ping && now - new Date(status.last_ping).getTime() > 1.1 * DAY)
    found.push({ text: "The daily ping is late", detail: `It last came ${when(status.last_ping)}. You can run the day yourself below.` })
  return found
}
