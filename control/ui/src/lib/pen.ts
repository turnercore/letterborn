/** The pen's movements on a page, as the hand kept them: sizes in millimetres. */
export type Drawn = { size: [number, number]; pen_width: number; ink: number[]; strokes: [number, number][][] }

/** Where the strokes of one of their pages are, or null for a picture that was not written here. */
export const strokesOf = (page: string) => (/(-out|\/between\/[^/]+)\/page-\d+\.png(\?|$)/.test(page) ? page.replace(/\.png(?=\?|$)/, ".json") : null)

/** Whether there is something to write in it, as the public pages ask too. */
export const whole = (found: Drawn | null): found is Drawn => !!found?.size && found.size[0] > 0 && found.size[1] > 0 && !!found.strokes?.length && found.strokes.every((one) => one.length)

/** Writes a page on a canvas as it was written. The same drawing as on the public pages (sprite/penpal/pages.py). */
export function write(canvas: HTMLCanvasElement, { size, pen_width, ink: colour, strokes }: Drawn, done: () => void) {
  const scale = (canvas.clientWidth * Math.min(devicePixelRatio, 2)) / size[0]
  canvas.width = size[0] * scale
  canvas.height = size[1] * scale
  const ink = canvas.getContext("2d")!
  ink.scale(scale, scale)
  Object.assign(ink, { strokeStyle: `rgb(${colour})`, lineWidth: pen_width, lineCap: "round" })
  let [stroke, point, budget, time, frame] = [0, 0, 0, 0, 0]
  let before: number | undefined
  const tick = (now: number) => {
    const step = Math.min((now - (before ?? now)) / 1000, 0.25) // a hidden tab picks up where it left off
    before = now
    time += step
    budget += 150 * Math.exp(0.3 * time) * step // points: a hand's pace at first, then ever faster
    ink.beginPath()
    while (budget > 0 && stroke < strokes.length) {
      const p = strokes[stroke]
      const b = p[point]
      const [a, c] = [p[point - 1] ?? b, p[point + 1] ?? b]
      const d = p[point + 2] ?? c
      ink.moveTo(...b) // Catmull-Rom, as the hand draws it; 0.01 because a canvas skips a dot of no length
      ink.bezierCurveTo(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0] + 0.01, c[1])
      budget--
      if (++point > p.length - 2) {
        const next = strokes[++stroke]?.[(point = 0)]
        budget -= next ? 4 + Math.min(Math.hypot(next[0] - c[0], next[1] - c[1]), 60) / 2 : 0 // the pen in the air
      }
    }
    ink.stroke()
    if (stroke < strokes.length) frame = requestAnimationFrame(tick)
    else done()
  }
  frame = requestAnimationFrame(tick)
  return () => cancelAnimationFrame(frame)
}
