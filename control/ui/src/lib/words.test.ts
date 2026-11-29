import assert from "node:assert/strict"
import { test } from "node:test"

import type { Overview, Settings, Status } from "./api.ts"
import { judged, needs, nextRun, painter, say, sealed } from "./words.ts"

const NOW = Date.parse("2026-11-24T12:00:00Z")
const quiet: Status = {
  pals: [{ pal: "g", name: "Guanglu" }],
  running: false,
  last_run: { started: "2026-11-23T20:16:00Z", finished: "2026-11-23T20:30:00Z", errors: 0 },
  births: [],
  held_paper: [],
  unsent_email: [],
  unsorted: [],
}
const overview = (status: Partial<Status> | null, rest: Partial<Overview> = {}): Overview => ({
  home: { url: "https://x.example", public: true, version: "v1", installing: false, failed: false, log: "" },
  version: "v1",
  problem: null,
  status: status && { ...quiet, ...status },
  ...rest,
})
const texts = (one: Overview) => needs(one, NOW).map((need) => need.text)

test("the next run is the next time the ping comes round", () => {
  const at = (last: string) => new Date(nextRun(last, NOW)).toISOString()
  assert.equal(at("2026-11-23T20:16:00Z"), "2026-11-24T20:16:00.000Z")
  assert.equal(at("2026-11-21T20:16:00Z"), "2026-11-24T20:16:00.000Z") // missed two
  assert.equal(at("2026-11-24T12:00:00Z"), "2026-11-25T12:00:00.000Z") // this moment
})

test("a quiet house needs nothing", () => {
  assert.deepEqual(texts(overview({})), [])
  assert.deepEqual(texts(overview({ last_ping: "2026-11-23T20:16:00Z" })), [])
})

test("what needs the owner is said", () => {
  const unsent = { pal: "g", letter: "0004", status: "held", reason: "the cap" }
  assert.deepEqual(
    texts(
      overview({
        pals: [{ pal: "g", name: "Guanglu", problems: [{ letter: "0003", error: "no" }] }, { pal: "i", name: "Ilse", error: "their ledger cannot be read" }],
        held_paper: [unsent],
        unsent_email: [{ ...unsent, letter: "0000", status: "failed" }],
        unsorted: [1],
        births: [
          { started: "2026-11-24T11:00:00Z", finished: null, name: "Ana", error: "it stopped half way" },
          { started: "2026-11-01T11:00:00Z", finished: null, name: "Old", error: "it stopped half way" },
        ],
        last_run: { ...quiet.last_run!, errors: 2 },
        last_ping: "2026-11-22T20:16:00Z",
      })
    ),
    [
      "Guanglu had trouble with letter 3",
      "Ilse’s letters cannot be shown",
      "Guanglu’s reply to letter 4, on paper, has not been sent",
      "Guanglu’s first letter, by email, could not be sent",
      "1 letter names nobody who lives here",
      "Ana could not be brought to life",
      "The last run had 2 errors",
      "The daily ping is late",
    ]
  )
})

test("a letter that costs postage asks first, and one on its way does not", () => {
  const one = { pal: "g", letter: "0005", status: "", reason: null }
  const waiting = [{ ...one, proactive: true, pages: ["1", "2"] }, { ...one, letter: "0004", proactive: false, pages: ["1"] }]
  assert.deepEqual(texts(overview({ waiting })), ["Guanglu’s unprompted letter is ready to be posted", "Guanglu’s reply to letter 4 is ready to be posted"])
  const held = (status: string, running: boolean, reason: string | null = null) => texts(overview({ running, held_paper: [{ ...one, status, reason }] })).length
  assert.deepEqual([held("release", false), held("release", false, "used up"), held("sending", true), held("sending", false)], [0, 1, 0, 1])
})

test("a letter that waits is not shown before it is opened", () => {
  const out = (status: string, choices: string[] = []) => sealed({ status, choices } as never)
  assert.deepEqual([out("waiting"), out("release", ["release", "discard"]), out("release", ["release", "redraw"]), out("discarded"), out("sent"), out("held")], [true, true, false, true, false, false])
})

test("a home that is behind, private or unreadable is said, one that is updating is not", () => {
  const home = overview({}).home!
  assert.deepEqual(texts(overview({}, { version: "v2" })), ["Their home is on an older version"])
  assert.deepEqual(texts(overview({}, { version: "v2", home: { ...home, installing: true } })), [])
  assert.deepEqual(texts(overview(null, { problem: "no", home: { ...home, failed: true, public: false } })), [
    "The last update of their home did not finish",
    "The diary cannot be seen by anybody else",
    "The status could not be read",
  ])
})

test("activity is said in plain words", () => {
  const one = { at: "2026-11-24T08:00:00Z", pal: "g", name: "Guanglu", letter: "0003", channel: "paper" }
  const said = (change: object) => say({ ...one, kind: "sent", ...change })
  assert.equal(said({}), "Guanglu’s reply to letter 3 went to the printer")
  assert.equal(said({ channel: "email", letter: "0000" }), "Guanglu’s first letter went out by email")
  assert.equal(said({ proactive: true, kind: "handed" }), "Guanglu’s unprompted letter was handed to the post")
  assert.equal(said({ kind: "arrived" }), "A letter came for Guanglu, on paper")
  assert.equal(said({ kind: "arrived", pal: null, name: null, letter: null }), "A letter came that names nobody here")
  assert.equal(said({ kind: "diary", date: "2026-11-23", letter: null, channel: null }), "Guanglu wrote the diary for 23 November")
  assert.equal(said({ kind: "note", to_name: "Hildegard", letter: null, channel: null }), "Guanglu wrote Hildegard a note")
})

test("what Jev said is shown with how sure it was", () => {
  assert.equal(judged({ answer: "no", confidence: 0.894, sure: true }), "Jev: no, 89% sure")
  assert.equal(judged({ answer: "yes", confidence: 0.62, sure: false, then: "no" }), "Jev: yes, 62% sure, not enough; the writer decided no")
  assert.equal(judged({ answer: "yes", confidence: 0.62, sure: false }), "Jev: yes, 62% sure, not enough")
})

test("the only painter there is, is chosen", () => {
  const key = { connector: "https://x.example" }
  const who = (writer: string, rest: object) => painter({ provider: { name: writer }, portrait: {}, ...rest } as Settings, writer)
  assert.equal(who("claude", {}), "")
  assert.equal(who("claude", { gemini: key, deepseek: key }), "gemini")
  assert.equal(who("claude", { gemini: key, openai: key }), "") // theirs to pick
  assert.equal(who("claude", { openai: key, portrait: { provider: "" } }), "openai")
  assert.equal(who("codex", { gemini: key }), "") // paints as well
  assert.equal(who("claude", { gemini: key, portrait: { provider: "none" } }), "none")
})
