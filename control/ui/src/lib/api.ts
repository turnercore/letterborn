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
  place?: { name: string; country: string }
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
export type Unsent = { pal: string; letter: string; status: string; reason: string | null }
export type Activity = {
  at: string
  kind: string
  pal: string | null
  name: string | null
  letter: string | null
  channel: string | null
  date?: string
}
export type Status = {
  pals: Pal[]
  running: boolean
  last_run: {
    started: string
    finished: string | null
    errors: number
    lines?: { pal: string | null; text: string; error: string | null }[]
  } | null
  births: { started: string; finished: string | null; step?: string | null; name?: string | null; place?: string | null; error?: string | null }[]
  held_paper: Unsent[]
  unsent_email: Unsent[]
  unsorted: unknown[]
  paper?: { enabled: boolean; sent_this_month: number | null; cap: number }
  last_ping?: string | null
  activity?: Activity[]
}
export type Overview = HomeReply & { status: Status | null; problem: string | null }

export type Settings = {
  owner?: { postal_address?: string[] }
  provider: { name: string; model?: string; image_model?: string }
  letters: { max_pages: number }
  paper: { enabled: boolean; monthly_cap: number; colour?: boolean }
  pingen?: { client_id?: string }
}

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
