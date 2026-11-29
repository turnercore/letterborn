export type Home = {
  url: string
  public: boolean
  version: string
  installing: boolean
  failed: boolean
  log: string
}
export type HomeReply = { home: Home | null; version: string }

export type Pal = {
  pal: string
  name: string
  error?: string
  place?: { name: string; country: string; lat: number; lon: number; timezone: string }
  born?: string
  paused?: boolean
  days_lived?: number
  page?: string
  avatar?: string | null
  problems?: { letter: string; error: string }[]
  totals?: {
    received: number
    replied: number
    waiting: number
    by_email: number
    by_paper: number
    diary_entries: number
    last_in: string | null
    last_out: string | null
  }
}
export type Unsent = { pal: string; letter: string; status: string; reason: string | null; proactive?: boolean }
/** A letter on paper that is ready and waits for the owner's go-ahead. */
export type Waiting = { pal: string; letter: string; proactive: boolean; pages: string[] }
export type Unsorted = { id: string; received: string; state: string; text: string | null; files: string[] }
export type Letter = {
  letter: string
  state: string
  error: string | null
  in: { channel: string; received: string; text: string | null; files: string[] } | null
  out: {
    channel: string
    status: string
    reason: string | null
    answered: string | null
    sent: string | null
    handed: string | null
    delivery: string | null
    text: string | null
    pages: string[]
    choices?: string[]
    proactive?: boolean
  } | null
}
/** A letter from one pen pal to another. Either may have moved out since. */
export type Between = { id: string; from: string; to: string; from_name: string; to_name: string; written: string; text: string; pages: string[] }
export type Penpal = {
  pal: string
  name: string
  place: { name: string; country: string; timezone: string }
  born: string
  days_lived: number
  paused: boolean
  page: string
  avatar: string | null
  weather: { now: string; temperature: number } | null
  totals: NonNullable<Pal["totals"]>
  letters: Letter[]
  between?: Between[]
  diary: { date: string; text: string; published: boolean }[]
  activity: Activity[]
}
export type Activity = {
  at: string
  kind: string
  pal: string | null
  name: string | null
  letter: string | null
  channel: string | null
  date?: string
  to_name?: string
  proactive?: boolean
}
export type Birth = {
  birth: string
  started: string
  finished: string | null
  step?: string | null
  name?: string | null
  place?: string | null
  pal?: string | null
  error?: string | null
}
/** What Jev was asked in a step. When it was not sure enough, the writer decided: `then`, unless that failed. */
export type Judged = { answer: string; confidence: number; sure: boolean; then?: string }
/** What the providers themselves reported, and never an estimate. */
export type Usage = Record<"input" | "output" | "cache_read" | "reasoning" | "images" | "calls", number | null | undefined>
export type Status = {
  pals: Pal[]
  running: boolean
  last_run: {
    started: string
    finished: string | null
    errors: number
    only?: "post" | "diary" | null
    lines?: { pal: string | null; text: string; error: string | null; judged?: Judged[] }[]
  } | null
  births: Birth[]
  waiting?: Waiting[]
  held_paper: Unsent[]
  unsent_email: Unsent[]
  unsorted: Unsorted[]
  paper?: { enabled: boolean; sent_this_month: number | null; cap: number; auto_send?: boolean }
  owner?: { email_confirmed: boolean }
  last_ping?: string | null
  usage?: Record<"last_run" | "month" | "total", Usage | null | undefined>
  activity?: Activity[]
}
export type Overview = HomeReply & { status: Status | null; problem: string | null }

export type Settings = {
  owner?: { name?: string; email?: string; postal_address?: string[] }
  agentmail?: { connector?: string; inbox?: string }
  exa?: { connector?: string }
  typesafe?: { connector?: string }
  pinecone?: { connector?: string }
  box?: { connector?: string }
  dropscan?: { connector?: string; scanbox?: string }
  provider: { name: string; model?: string; base_url?: string; image_model?: string; research_model?: string; decision_model?: string }
  openai?: { connector?: string }
  gemini?: { connector?: string }
  deepseek?: { connector?: string }
  ollama?: { connector?: string }
  portrait?: { provider?: string; model?: string }
  letters: { max_pages: number }
  paper: { enabled: boolean; monthly_cap: number; colour?: boolean; auto_send?: boolean }
  proactive?: { enabled: boolean; min_days: number; allow_paper: boolean }
  pingen?: { client_id?: string }
  house?: { penpals_write_each_other: boolean; open_letters?: boolean; open_letters_daily_cap?: number; open_letters_url?: string }
}

export type PaperTest = { ok: boolean; pingen: { ok: boolean; message: string }; dropscan: { ok: boolean; message: string; begun: string | null } }

export type Setup = { settings: Settings; status: Status; sprite: string }

export type Place = { id: number; name: string; country: string; lat: number; lon: number; population: number; local_time?: string; weather?: string | null }
export type Candidate = {
  candidate: string
  state: "working" | "ready" | "failed"
  place: Place
  person: { name: string; age: number; work: string; line: string; signature: string } | null
  lines: string[]
  portrait: string | null
  error: string | null
}
export type Codex = { signed_in: boolean; waiting: boolean; link: string | null; code: string | null; problem: string }

/** An image or scan in a pen pal's folder. The address changes when the letter does, because they are kept for a while. */
export const picture = (pal: string, path: string, of?: { status?: string; answered?: string | null } | null) =>
  `/api/penpals/${pal}/${path}${of ? `?v=${encodeURIComponent(`${of.status} ${of.answered}`)}` : ""}`

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  let reply: Response
  try {
    reply = await fetch(`/api/${path}`, body === undefined ? undefined : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, "The control app did not answer. Check your connection and try again.")
  }
  const answer = await reply.json().catch(() => null)
  if (!reply.ok || answer === null) {
    throw new ApiError(reply.status, answer?.error ?? `The control app answered with error ${reply.status}.`)
  }
  return answer
}
