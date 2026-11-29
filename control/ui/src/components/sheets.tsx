import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { strokesOf, whole, write, type Drawn } from "@/lib/pen"

/** Page images as small sheets, which open at their full size. */
export function Sheets({ pages, of }: { pages: string[]; of: string }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [at, setAt] = useState(0)
  const [shown, setShown] = useState(false)
  const [drawn, setDrawn] = useState<{ page: string; strokes: Drawn } | null>(null)
  const [writing, setWriting] = useState(false)
  const page = pages[at]
  const strokes = drawn?.page === page ? drawn.strokes : null
  useEffect(() => {
    setWriting(false)
    const from = shown && strokesOf(page)
    if (!from) return
    let stopped = false
    // A page from before strokes were kept has none, and is simply looked at.
    fetch(from)
      .then((reply) => (reply.ok ? reply.json() : null))
      .then((found) => !stopped && whole(found) && setDrawn((had) => (had?.page === page ? had : { page, strokes: found })))
      .catch(() => {})
    return () => {
      stopped = true
    }
  }, [shown, page])
  const open = (i: number) => {
    setAt(i)
    setShown(true)
    dialog.current?.showModal()
  }
  return (
    <>
      <div className="flex flex-wrap gap-3">
        {pages.map((page, i) => (
          <button
            key={page}
            type="button"
            className="w-32 cursor-zoom-in bg-card shadow-[0_1px_4px_rgb(24_34_92/0.3)] outline-none focus-visible:ring-3 focus-visible:ring-ring sm:w-44"
            onClick={() => open(i)}
          >
            <img src={page} loading="lazy" alt={`Page ${i + 1} of ${of}. Open it.`} className="aspect-[1/1.414] w-full object-cover object-top" />
          </button>
        ))}
      </div>
      <dialog
        ref={dialog}
        aria-label={of}
        className="m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-transparent p-4 backdrop:bg-[#18225c]/70"
        onClose={() => setShown(false)}
        onClick={(event) => event.target === event.currentTarget && dialog.current?.close()}
        onKeyDown={(event) => {
          if (event.key === "ArrowRight") setAt(Math.min(pages.length - 1, at + 1))
          if (event.key === "ArrowLeft") setAt(Math.max(0, at - 1))
        }}
      >
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-3">
          <div className="sticky top-0 flex flex-wrap items-center gap-2 bg-card p-2 pl-4">
            <p aria-live="polite" className="mr-auto">
              Page {at + 1} of {pages.length}
            </p>
            <div className="flex gap-2 max-sm:order-last max-sm:-ml-2 max-sm:w-full">
              {strokes && (
                <Button variant="outline" onClick={() => setWriting(!writing)}>
                  {writing ? "Show it all" : "Watch it write"}
                </Button>
              )}
              <Button variant="ghost" disabled={!at} onClick={() => setAt(at - 1)}>
                Previous
              </Button>
              <Button variant="ghost" disabled={at >= pages.length - 1} onClick={() => setAt(at + 1)}>
                Next
              </Button>
            </div>
            <Button onClick={() => dialog.current?.close()}>Close</Button>
          </div>
          <div className="relative">
            <img src={page} alt={`Page ${at + 1} of ${of}`} className="w-full bg-card" />
            {writing && strokes && <Writing strokes={strokes} done={() => setWriting(false)} />}
          </div>
        </div>
      </dialog>
    </>
  )
}

/** The same sheet, empty, on which the page is written once more. */
function Writing({ strokes, done }: { strokes: Drawn; done: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const last = useRef(done)
  last.current = done
  useEffect(() => write(canvas.current!, strokes, () => last.current()), [strokes])
  return <canvas ref={canvas} aria-hidden="true" className="sheet absolute inset-0 size-full" />
}
