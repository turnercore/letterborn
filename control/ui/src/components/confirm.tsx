import { useEffect, useRef, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"

type Props = { open: boolean; title: string; yes: string; no?: string; busy?: boolean; onYes: () => void; onNo: () => void; children: ReactNode }

/** Asks before something that matters. The browser's own dialog, because Radix styles the page in a way our policy forbids. */
export function Confirm({ open, title, yes, no = "Leave it", busy, onYes, onNo, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (open) dialog.current?.showModal()
    else dialog.current?.close()
  }, [open])
  return (
    <dialog
      ref={dialog}
      aria-labelledby="confirm"
      className="airmail m-auto w-[min(34rem,calc(100vw-2rem))] text-foreground shadow-[0_10px_40px_rgb(24_34_92/0.3)] backdrop:bg-[#18225c]/55"
      onCancel={(event) => {
        event.preventDefault()
        onNo()
      }}
    >
      <div className="flex flex-col gap-5 p-6 sm:p-8">
        <h2 id="confirm" className="text-2xl leading-tight font-semibold">
          {title}
        </h2>
        {children}
        <div className="flex flex-wrap gap-3">
          <Button autoFocus variant="outline" onClick={onNo}>
            {no}
          </Button>
          <Button variant="destructive" disabled={busy} onClick={onYes}>
            {busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
            {yes}
          </Button>
        </div>
      </div>
    </dialog>
  )
}
