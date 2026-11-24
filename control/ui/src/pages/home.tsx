import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Waking } from "@/components/waking"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { api, type HomeReply } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction, useLoad, useRepeat } from "@/lib/use-load"

export function HomePage() {
  const { data, error, load, setData } = useLoad<HomeReply>("home")
  const build = useAction()
  const home = data?.home
  const installing = !!home?.installing
  useRepeat(installing, 5000, load)
  return (
    <>
      <p className="-mb-6 text-muted-foreground">Step 2 of 7</p>
      <Page title="Their home">
        <div className="flex max-w-prose flex-col items-start gap-5">
          {error && <Problem title="Their home could not be reached">{error.message}</Problem>}
          {build.error && <Problem>{build.error}</Problem>}
          {!data ? (
            error ? <Button onClick={load}>Try again</Button> : <Waking />
          ) : (
            <>
              <div role="status">
                {installing ? (
                  <p className="flex items-center gap-3">
                    <Spinner aria-hidden="true" />
                    Moving in. This takes a few minutes; you can close this page and come back.
                  </p>
                ) : !home ? (
                  <p>
                    Your pen pals live on a Fly Sprite, a small computer that sleeps when nobody needs it. One button makes it, moves everything in and
                    puts their public diary page online.
                  </p>
                ) : home.failed ? (
                  <p>Moving in did not finish. Nothing was lost; try again.</p>
                ) : home.version ? (
                  <p>
                    They have a home. Their public diary will be at{" "}
                    <a className="underline" href={home.url}>
                      {home.url}
                    </a>
                    .
                  </p>
                ) : (
                  <p>The Sprite is there, but nobody has moved in yet.</p>
                )}
              </div>
              {home?.log && (installing || home.failed) && (
                <pre className="w-full overflow-x-auto bg-card p-4 text-sm whitespace-pre-wrap">{home.log}</pre>
              )}
              {home?.version && !installing && !home.failed && <Button onClick={() => go("/mind")}>Continue</Button>}
              {!installing && (
                <>
                  {home?.version && <p>If something seems broken, you can make their home again. Nothing they have written is touched.</p>}
                  <Button
                    variant={home?.version && !home.failed ? "outline" : "default"}
                    disabled={build.busy}
                    onClick={() => build.act(async () => setData(await api<HomeReply>("home", {})))}
                  >
                    {build.busy && <Spinner data-icon="inline-start" aria-hidden="true" />}
                    {build.busy ? "Starting" : !home ? "Make their home" : home.version ? "Repair or update" : "Try again"}
                  </Button>
                </>
              )}
            </>
          )}
        </div>
      </Page>
    </>
  )
}
