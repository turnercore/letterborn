import { useState } from "react"

import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Sheets } from "@/components/sheets"
import { Button } from "@/components/ui/button"
import { Waking } from "@/components/waking"
import { api, type Overview, type Status, type Unsorted } from "@/lib/api"
import { useAction, useLoad } from "@/lib/use-load"
import { when } from "@/lib/words"

/** Post that names nobody who lives here. */
export function UnsortedPage() {
  const { data, error, load, setData } = useLoad<Overview>("overview")
  const status = data?.status
  return (
    <Page title="Who are these for?">
      {!status ? (
        error || data?.problem ? (
          <div className="flex max-w-prose flex-col items-start gap-5">
            <Problem title="Their home could not be reached">{error?.message ?? data?.problem}</Problem>
            <Button onClick={load}>Try again</Button>
          </div>
        ) : (
          <Waking />
        )
      ) : !status.unsorted.length ? (
        <p>Every letter has found its reader.</p>
      ) : (
        <>
          {error && <Problem title="This page could not be brought up to date">{error.message}</Problem>}
          <p className="max-w-prose">These letters name nobody who lives here. Say who each is for, and they read it on the next run.</p>
          <ul className="flex flex-col gap-10">
            {status.unsorted.map((item) => (
              <Item key={item.id} item={item} pals={status.pals} gone={() => setData((now) => now && { ...now, status: now.status && { ...now.status, unsorted: now.status.unsorted.filter((one) => one.id !== item.id) } })} />
            ))}
          </ul>
        </>
      )}
    </Page>
  )
}

function Item({ item, pals, gone }: { item: Unsorted; pals: Status["pals"]; gone: () => void }) {
  const { busy, error, act } = useAction()
  const [to, setTo] = useState("")
  const files = item.files.map((path) => `/api/unsorted/${item.id}/${path.split("/").at(-1)}`)
  const pictures = files.filter((file) => /\.(png|jpe?g|webp)$/.test(file))
  return (
    <li className="flex flex-col items-start gap-4 bg-card p-6 shadow-[0_1px_0_var(--border),3px_4px_0_#d5e0f0] sm:p-8">
      <h2 className="text-xl font-semibold">Came {when(item.received)}</h2>
      {pictures.length > 0 && <Sheets pages={pictures} of="this letter" />}
      {files
        .filter((file) => file.endsWith(".pdf"))
        .map((file) => (
          <a key={file} className="underline" href={file} download>
            Download the scan
          </a>
        ))}
      {item.text ? (
        <p className="paper max-h-96 w-full max-w-3xl overflow-y-auto p-6 font-heading leading-relaxed break-words whitespace-pre-line shadow-[0_1px_4px_rgb(24_34_92/0.3)]">{item.text}</p>
      ) : (
        <p className="text-muted-foreground">Not read yet.</p>
      )}
      {error && <Problem>{error}</Problem>}
      <div className="flex flex-wrap items-center gap-3" role="group" aria-label="Who is it for?">
        {pals.map((pal) => (
          <Button
            key={pal.pal}
            variant="outline"
            disabled={busy}
            onClick={() => {
              setTo(pal.name)
              act(async () => {
                await api(`unsorted/${item.id}/assign`, { pal: pal.pal })
                gone()
              })
            }}
          >
            {busy && to === pal.name ? `Giving it to ${pal.name}` : `For ${pal.name}`}
          </Button>
        ))}
        {!pals.length && <p>Nobody lives here yet.</p>}
      </div>
    </li>
  )
}
