import assert from "node:assert/strict"
import { test } from "node:test"

import { strokesOf, whole } from "./pen.ts"
import { dusk, sun } from "./sun.ts"

test("the sun stands over Greenwich at noon, and over the tropics at the solstices", () => {
  const june = sun(new Date("2026-06-21T12:00:00Z"))
  assert.ok(Math.abs(june.lat - 23.4) < 0.2 && Math.abs(june.lon) < 0.001)
  const december = sun(new Date("2026-12-21T18:00:00Z"))
  assert.ok(Math.abs(december.lat + 23.4) < 0.2 && Math.abs(december.lon + 90) < 0.001)
})

test("it is night where it is night", () => {
  const dark = (at: string, lat: number, lon: number) => {
    const { line, darkPole } = dusk(new Date(at))
    const edge = line[Math.round((lon + 180) / 3)][1]
    return darkPole === 90 ? lat > edge : lat < edge
  }
  assert.equal(dark("2026-11-24T12:00:00Z", 52, 13), false) // Berlin, lunch
  assert.equal(dark("2026-11-24T20:00:00Z", 52, 13), true)
  assert.equal(dark("2026-11-24T12:00:00Z", 78, 15), true) // Svalbard, polar night
  assert.equal(dark("2026-06-24T00:00:00Z", 78, 15), false) // and its midnight sun
  assert.equal(dark("2026-11-24T16:00:00Z", -32, -65), false) // Argentina, midday
  assert.equal(dark("2026-11-24T16:00:00Z", 31, 104), true) // Sichuan, midnight
})

test("a stroke file with nothing to write is left alone", () => {
  const page = { size: [210, 297] as [number, number], pen_width: 0.5, ink: [0, 0, 0], strokes: [[[1, 2]]] as [number, number][][] }
  assert.ok(whole(page))
  for (const bad of [null, {}, { error: "x" }, { ...page, strokes: [] }, { ...page, strokes: [[]] }, { ...page, size: [0, 1] }]) assert.equal(whole(bad as never), false)
})

test("only what was written here has strokes", () => {
  assert.equal(strokesOf("/api/penpals/x/letters/0001-out/page-2.png?v=a.png"), "/api/penpals/x/letters/0001-out/page-2.json?v=a.png")
  assert.equal(strokesOf("/api/penpals/x/between/20261124T101119123456-0a9f/page-1.png"), "/api/penpals/x/between/20261124T101119123456-0a9f/page-1.json")
  assert.equal(strokesOf("/api/penpals/x/letters/0001-in-1.png"), null)
})
