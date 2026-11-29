import type { ReactNode } from "react"

import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Waking } from "@/components/waking"
import { Button } from "@/components/ui/button"
import type { Settings, Setup } from "@/lib/api"
import { useLoad } from "@/lib/use-load"

/** A step of the wizard that needs the settings. Once somebody lives here it is a page of the panel. */
export function SetupPage({ step, title, children }: { step: number; title: string; children: (setup: Setup, saved: (now: Settings) => void) => ReactNode }) {
  const { data, error, load, setData } = useLoad<Setup>("setup")
  return (
    <>
      {!data?.status.pals.length && <p className="-mb-6 text-muted-foreground">Step {step} of 7</p>}
      <Page title={title}>
        {data ? (
          children(data, (settings) => setData({ ...data, settings }))
        ) : error ? (
          <div className="flex max-w-prose flex-col items-start gap-5">
            <Problem title="Their home could not be reached">{error.message}</Problem>
            <Button onClick={load}>Try again</Button>
          </div>
        ) : (
          <Waking />
        )}
      </Page>
    </>
  )
}
