import { useState } from "react"

import { Confirm } from "@/components/confirm"
import { Problem } from "@/components/notice"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { api } from "@/lib/api"
import { useAction } from "@/lib/use-load"

type Props = { pal: string; letter: string; /** What it is, for those who cannot see where the buttons are. */ of: string; release?: boolean; onDone: (status: string) => unknown }

/** Whether a letter on paper is worth its postage. */
export function GoAhead({ pal, letter, of, release = true, onDone }: Props) {
  const send = useAction()
  const discard = useAction()
  const [asking, setAsking] = useState(false)
  const busy = send.busy || discard.busy
  const choose = (choice: string) => async () => {
    const { status } = await api<{ status: string }>(`penpals/${pal}/letters/${letter}/${choice}`, {})
    setAsking(false)
    await onDone(status)
  }
  return (
    <div className="flex flex-col items-start gap-3">
      {send.error && <Problem title="It was not sent">{send.error}</Problem>}
      <div className="flex flex-wrap gap-3">
        {release && (
          <Button disabled={busy} aria-label={`Send it: ${of}`} onClick={() => send.act(choose("release"))}>
            {send.busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
            Send it
          </Button>
        )}
        <Button variant="outline" disabled={busy} aria-label={`Discard: ${of}`} onClick={() => setAsking(true)}>
          Discard
        </Button>
      </div>
      <Confirm open={asking} title="Discard this letter?" yes="Discard it" no="Keep it" busy={discard.busy} onYes={() => discard.act(choose("discard"))} onNo={() => setAsking(false)}>
        <p>It is never posted, and no other is written in its place. You can still read it on their page.</p>
        {discard.error && <Problem>{discard.error}</Problem>}
      </Confirm>
    </div>
  )
}
