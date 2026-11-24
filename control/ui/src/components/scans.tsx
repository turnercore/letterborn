import { useEffect, useRef, useState } from "react"

import { Problem } from "@/components/notice"
import { Sheets } from "@/components/sheets"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { api } from "@/lib/api"
import { useAction } from "@/lib/use-load"

/** A letter that came as a PDF: its pages when they are asked for, and the file itself. */
export function Scans({ from, files, of }: { from: string; files: string[]; of: string }) {
  const { busy, error, act } = useAction()
  const [pages, setPages] = useState<string[]>()
  const sheets = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (pages) sheets.current?.focus() // the button that had it is gone
  }, [pages])
  return (
    <div className="flex flex-col items-start gap-4">
      {error && <Problem title="The pages could not be shown">{error}</Problem>}
      {pages ? (
        <div ref={sheets} tabIndex={-1} role="group" aria-label={`The pages of ${of}`} className="outline-none">
          <Sheets pages={pages} of={of} />
        </div>
      ) : (
        <Button variant="outline" disabled={busy} onClick={() => act(async () => setPages((await api<{ pages: string[] }>(from)).pages))}>
          {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
          {busy ? "Getting the pages" : "Show the pages"}
        </Button>
      )}
      {files.map((file) => (
        <a key={file} className="underline" href={file} download>
          Download the scan
        </a>
      ))}
    </div>
  )
}
