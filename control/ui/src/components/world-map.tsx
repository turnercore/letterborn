import { MinusIcon, PlusIcon } from "lucide-react"
import { useEffect, useMemo, useRef, useState, type MouseEvent, type PointerEvent } from "react"
import { feature, mesh } from "topojson-client"
import type { GeometryCollection, Topology } from "topojson-specification"
import countries from "world-atlas/countries-50m.json?url"

import { Button } from "@/components/ui/button"

// Degrees east of 180 W, and south of 84 N. Antarctica has nobody to write to.
const WIDTH = 360
const HEIGHT = 141
const CLOSEST = 8

type View = { x: number; y: number; w: number }
type Pin = { lat: number; lon: number; name: string }

const draw = (lines: number[][][], close: string) =>
  lines
    .flatMap((line) => {
      // A line across the date line goes on past the edge of the map, and comes in again at the other one.
      let turn = 0
      const whole = line.map(([lon, lat], i) => {
        const step = i ? lon - line[i - 1][0] : 0
        if (Math.abs(step) > 180) turn -= Math.sign(step) * 360
        return [lon + turn, lat]
      })
      const crosses = whole.some(([lon]) => Math.abs(lon) > 180)
      return (crosses ? [-360, 0, 360] : [0]).map(
        (by) => `M${whole.map(([lon, lat]) => `${(lon + by + 180).toFixed(2)},${(84 - lat).toFixed(2)}`).join("L")}${close}`,
      )
    })
    .join("")

export function useWorld(atlas: string) {
  const [world, setWorld] = useState<{ land: string; borders: string } | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    fetch(atlas)
      .then((reply) => reply.json())
      .then((topology: Topology<{ land: GeometryCollection; countries?: GeometryCollection }>) => {
        const shapes = feature(topology, topology.objects.land).features.flatMap(({ geometry }) =>
          geometry.type === "MultiPolygon" ? geometry.coordinates.flat() : geometry.type === "Polygon" ? geometry.coordinates : [],
        )
        const { countries } = topology.objects
        setWorld({ land: draw(shapes, "Z"), borders: countries ? draw(mesh(topology, countries, (a, b) => a !== b).coordinates, "") : "" })
      })
      .catch(() => setFailed(true))
  }, [atlas])
  return { world, failed }
}

/** The world, to click on. The search beside it does the same for those who cannot. */
export function WorldMap({ pin, onPick }: { pin: Pin | null; onPick: (lat: number, lon: number) => void }) {
  const { world, failed } = useWorld(countries)
  const box = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 1, height: 1 })
  const [view, setView] = useState<View>({ x: 80, y: 0, w: WIDTH }) // Where the world does not fit, it opens on the Atlantic
  const drag = useRef<{ x: number; y: number; view: View; moved: boolean } | null>(null)
  const flight = useRef(0)

  const shape = size.width / size.height
  const widest = Math.min(WIDTH, HEIGHT * shape)
  const fit = ({ x, y, w }: View): View => {
    const width = Math.min(widest, Math.max(CLOSEST, w))
    return {
      x: Math.min(WIDTH - width, Math.max(0, x)),
      y: Math.min(HEIGHT - width / shape, Math.max(0, y)),
      w: width,
    }
  }
  const now = fit(view)
  const scale = size.width / now.w // pixels in a degree
  const at = pin ? (pin.lon + 180 - now.x) / now.w : 0

  const zoom = (by: number, at = { x: size.width / 2, y: size.height / 2 }) => {
    cancelAnimationFrame(flight.current)
    setView((old) => {
      const from = fit(old)
      const w = Math.min(widest, Math.max(CLOSEST, from.w * by))
      return fit({ x: from.x + (at.x / size.width) * (from.w - w), y: from.y + (at.y / size.height) * ((from.w - w) / shape), w })
    })
  }
  const latest = useRef(zoom)
  latest.current = zoom

  useEffect(() => {
    const element = box.current!
    const watch = new ResizeObserver(() => {
      if (element.clientWidth && element.clientHeight) setSize({ width: element.clientWidth, height: element.clientHeight })
    })
    watch.observe(element)
    // React's own wheel listener cannot stop the page from scrolling.
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      const edge = element.getBoundingClientRect()
      latest.current(Math.exp(event.deltaY * 0.002), { x: event.clientX - edge.left, y: event.clientY - edge.top })
    }
    element.addEventListener("wheel", wheel, { passive: false })
    return () => {
      watch.disconnect()
      element.removeEventListener("wheel", wheel)
      cancelAnimationFrame(flight.current)
    }
  }, [])

  // Flies to the place that was found.
  useEffect(() => {
    if (!pin || size.width === 1) return
    const from = now
    const w = Math.min(from.w, 70)
    const to = fit({ x: pin.lon + 180 - w / 2, y: 84 - pin.lat - w / shape / 2, w })
    const start = performance.now()
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches
    const step = (at: number) => {
      const done = still ? 1 : Math.min(1, (at - start) / 900)
      const part = 1 - (1 - done) ** 3
      setView({ x: from.x + (to.x - from.x) * part, y: from.y + (to.y - from.y) * part, w: from.w + (to.w - from.w) * part })
      if (done < 1) flight.current = requestAnimationFrame(step)
    }
    flight.current = requestAnimationFrame(step)
    return () => cancelAnimationFrame(flight.current)
    // Only when the place changes, not with every step of the way.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pin?.lat, pin?.lon, size.width > 1])

  const down = (event: PointerEvent) => {
    if (event.button) return
    cancelAnimationFrame(flight.current)
    drag.current = { x: event.clientX, y: event.clientY, view: now, moved: false }
  }
  const move = (event: PointerEvent) => {
    const from = drag.current
    if (!from || !event.buttons) return
    const [dx, dy] = [event.clientX - from.x, event.clientY - from.y]
    if (!from.moved && Math.hypot(dx, dy) < 5) return
    if (!from.moved) event.currentTarget.setPointerCapture(event.pointerId)
    from.moved = true
    setView(fit({ x: from.view.x - dx / scale, y: from.view.y - dy / scale, w: from.view.w }))
  }
  const click = (event: MouseEvent) => {
    if (drag.current?.moved) return
    const edge = box.current!.getBoundingClientRect()
    onPick(84 - (now.y + (event.clientY - edge.top) / scale), now.x + (event.clientX - edge.left) / scale - 180)
  }

  const drawn = useMemo(
    () =>
      world && (
        <>
          <path d={world.land} className="fill-[#cfdcee] stroke-[#9fb2d6]" strokeWidth="0.75" vectorEffect="non-scaling-stroke" />
          <path d={world.borders} className="fill-none stroke-card" strokeWidth="0.75" vectorEffect="non-scaling-stroke" />
        </>
      ),
    [world],
  )
  return (
    <div className="relative bg-card shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0]">
      <div
        ref={box}
        className="relative aspect-[4/3] w-full cursor-crosshair touch-none overflow-hidden select-none sm:aspect-[360/141]"
        onPointerDown={down}
        onPointerMove={move}
        onClick={click}
      >
        <svg viewBox={`${now.x} ${now.y} ${now.w} ${now.w / shape}`} className="absolute inset-0 size-full" role="img" aria-label="A map of the world">
          {[...Array(13)].map((_, i) => (
            <path key={`x${i}`} d={`M${i * 30} 0V${HEIGHT}`} className="stroke-border/60" strokeWidth="1" vectorEffect="non-scaling-stroke" />
          ))}
          {[-30, 0, 30, 60].map((lat) => (
            <path key={lat} d={`M0 ${84 - lat}H${WIDTH}`} className="stroke-border/60" strokeWidth="1" vectorEffect="non-scaling-stroke" />
          ))}
          {drawn}
        </svg>
        {pin && (
          <div
            className="pointer-events-none absolute"
            style={{ left: at * size.width, top: (84 - pin.lat - now.y) * scale }}
          >
            <span key={pin.name} className="absolute -top-3 -left-3 size-6 animate-in rounded-full border-2 border-destructive duration-500 zoom-in-[4] fade-in" />
            <span className="absolute -top-1 -left-1 size-2 rounded-full bg-destructive" />
            <span className="absolute top-4 bg-card/85 px-1.5 font-semibold whitespace-nowrap" style={{ translate: `${at < 0.25 ? -10 : at > 0.75 ? -90 : -50}%` }}>{pin.name}</span>
          </div>
        )}
        {!world && <p className="absolute inset-0 grid place-items-center text-muted-foreground">{failed ? "The map could not be drawn. Search for a town instead." : "Unfolding the map"}</p>}
      </div>
      <div className="absolute bottom-3 left-3 flex flex-col gap-1">
        <Button variant="outline" size="icon" aria-label="Zoom in" onClick={() => zoom(0.6)}>
          <PlusIcon />
        </Button>
        <Button variant="outline" size="icon" aria-label="Zoom out" onClick={() => zoom(1 / 0.6)}>
          <MinusIcon />
        </Button>
      </div>
    </div>
  )
}
