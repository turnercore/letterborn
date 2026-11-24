import { useState, type FormEvent } from "react"

import { More } from "@/components/happened"
import { Link } from "@/components/link"
import { Minds, Painters } from "@/components/minds"
import { Problem } from "@/components/notice"
import { Page } from "@/components/page"
import { Waking } from "@/components/waking"
import { Button } from "@/components/ui/button"
import { Field, FieldContent, FieldDescription, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Switch } from "@/components/ui/switch"
import { api, type PaperTest, type Settings } from "@/lib/api"
import { useAction, useLoad } from "@/lib/use-load"
import { painter as usual, paints, SIGNATURE } from "@/lib/words"

const PAGES = ["1", "2", "3", "4"]

export function SettingsPage() {
  const { data, error, load, setData } = useLoad<Settings>("settings")
  return (
    <Page title="Settings">
      {data ? (
        <Form settings={data} saved={setData} />
      ) : error ? (
        <div className="flex max-w-prose flex-col items-start gap-5">
          <Problem title="The settings could not be read">{error.message}</Problem>
          <Button onClick={load}>Try again</Button>
        </div>
      ) : (
        <Waking />
      )}
    </Page>
  )
}

/** What is empty is also sent as null. */
const was = (value: unknown) => (value === "" ? null : value)

/** Only what was changed, so that a page left open does not undo what was set since. */
function changed(before: Settings, after: Record<string, Record<string, unknown>>) {
  const old = before as unknown as Record<string, Record<string, unknown> | undefined>
  return Object.fromEntries(
    Object.entries(after).map(([section, values]) => [
      section,
      Object.fromEntries(Object.entries(values).filter(([key, value]) => value !== (was(old[section]?.[key]) ?? (key === "colour" ? false : null)))),
    ]),
  )
}

function Form({ settings, saved }: { settings: Settings; saved: (now: Settings) => void }) {
  const { busy, error, act } = useAction()
  const [done, setDone] = useState(false)
  const [provider, setProvider] = useState(settings.provider.name)
  const [model, setModel] = useState(settings.provider.model ?? "")
  const [research, setResearch] = useState(settings.provider.research_model ?? "")
  const [decision, setDecision] = useState(settings.provider.decision_model ?? "")
  const [image, setImage] = useState(settings.portrait?.model ?? "")
  const [chosen, setPainter] = useState<string | null>(null)
  const painter = chosen ?? usual(settings, provider)
  const [pages, setPages] = useState(String(settings.letters.max_pages))
  const [paper, setPaper] = useState(settings.paper.enabled)
  const [cap, setCap] = useState(String(settings.paper.monthly_cap))
  const [colour, setColour] = useState(!!settings.paper.colour)
  const [each, setEach] = useState(!!settings.house?.penpals_write_each_other)
  const [open, setOpen] = useState(!!settings.house?.open_letters)
  const [daily, setDaily] = useState(String(settings.house?.open_letters_daily_cap ?? 20))
  const [auto, setAuto] = useState(!!settings.paper.auto_send)
  const [alone, setAlone] = useState(!!settings.proactive?.enabled)
  const [apart, setApart] = useState(String(settings.proactive?.min_days ?? 7))
  const [onPaper, setOnPaper] = useState(!!settings.proactive?.allow_paper)
  const postbox = settings.house?.open_letters !== undefined
  const ready = !!settings.pingen?.client_id && !!settings.owner?.postal_address

  const roles = settings.provider.research_model !== undefined

  // A model belongs to its provider.
  const choose = (name: string) => {
    const kept = name === settings.provider.name ? settings.provider : undefined
    setProvider(name)
    setModel(kept?.model ?? "")
    setResearch(kept?.research_model ?? "")
    setDecision(kept?.decision_model ?? "")
  }
  const save = (event: FormEvent) => {
    event.preventDefault()
    setDone(false)
    act(async () => {
      if (paper && !settings.paper.enabled) {
        const { dropscan, pingen } = await api<PaperTest>("paper/test", {})
        const wrong = [dropscan, pingen].filter((one) => !one.ok).map((one) => one.message)
        if (wrong.length) throw new Error(wrong.join(" "))
        if (!dropscan.begun) throw new Error("Paper post is not set up to the end. Save the paper part of Your address again.")
      }
      const now = await api<Settings>("settings", changed(settings, {
        provider: { name: provider, model: model.trim() || null, ...(roles && { research_model: research.trim() || null, decision_model: decision.trim() || null }) },
        ...(settings.portrait && { portrait: { provider: painter || null, model: image.trim() || null } }),
        letters: { max_pages: Number(pages) },
        paper: { enabled: paper, monthly_cap: Number(cap), colour, ...(settings.paper.auto_send !== undefined && { auto_send: auto }) },
        ...(settings.proactive && { proactive: { enabled: alone, allow_paper: onPaper, ...(alone && { min_days: Number(apart) }) } }),
        ...(settings.house && {
          house: {
            penpals_write_each_other: each,
            // The public pages send the postcards here.
            ...(postbox && { open_letters: open, ...(open && { open_letters_daily_cap: Number(daily), open_letters_url: location.origin }) }),
          },
        }),
      }))
      saved(now)
      setDone(true)
    })
  }
  return (
    <form className="flex max-w-2xl flex-col gap-12" onSubmit={save} onChange={() => setDone(false)}>
      <FieldSet>
        <FieldLegend>Writer</FieldLegend>
        <FieldDescription>
          Who thinks and writes for them. Choosing here does not sign you in to it; <Link href="/mind" className="underline">their mind</Link> does.
        </FieldDescription>
        <Minds settings={settings} value={provider} onChange={choose} keysOnly />
        <FieldGroup className="mt-3">
          <Field>
            <FieldLabel htmlFor="model">Model</FieldLabel>
            <Input id="model" value={model} maxLength={500} autoComplete="off" spellCheck={false} onChange={(event) => setModel(event.target.value)} aria-describedby="model-help" />
            <FieldDescription id="model-help">Leave it empty for the provider’s own default.{provider === "deepseek" && " Your letters come as pictures, which only deepseek-flash can read."}{provider === "ollama" && " Your letters come as pictures, so choose one that can read them, such as gemma4:31b."}</FieldDescription>
          </Field>
          {roles && (
            <More name="Advanced: different models by role" open={!!(settings.provider.research_model || settings.provider.decision_model)}>
              <FieldGroup className="mt-3">
                <p className="text-muted-foreground">One model for everything is the usual choice. Each must be a model of the writer chosen above, by the name its provider gives it.</p>
                <div>
                  <p className="font-semibold">Writing</p>
                  <p className="text-muted-foreground">
                    {model.trim() ? `The model above, ${model.trim()}.` : "The model above, which is the provider’s own default."} Recommended
                    after a blind test of letters: DeepSeek Flash (deepseek-flash), Gemini 4 Neon (gemini-4-neon) or GPT-6.2 Sol (gpt-6.2-sol).
                  </p>
                </div>
                <Field>
                  <FieldLabel htmlFor="research">Research &amp; spawning</FieldLabel>
                  <Input id="research" value={research} maxLength={500} autoComplete="off" spellCheck={false} onChange={(event) => setResearch(event.target.value)} aria-describedby="research-help" />
                  <FieldDescription id="research-help">Gets to know their towns, imagines new pen pals, and finds what to look up for a letter. Leave it empty to use the writing model.</FieldDescription>
                </Field>
                <Field>
                  <FieldLabel htmlFor="decision">Decisions</FieldLabel>
                  <Input id="decision" value={decision} maxLength={500} autoComplete="off" spellCheck={false} onChange={(event) => setDecision(event.target.value)} aria-describedby="decision-help" />
                  <FieldDescription id="decision-help">Makes the small decisions when Jev is not connected, or is unsure. Leave it empty to use the writing model.</FieldDescription>
                </Field>
              </FieldGroup>
            </More>
          )}
        </FieldGroup>
      </FieldSet>

      {settings.portrait && (
        <FieldSet>
          <FieldLegend>Portrait maker</FieldLegend>
          <FieldDescription>Who paints those born from now on. It need not be who writes.</FieldDescription>
          <Painters settings={settings} mind={provider} value={painter} onChange={(name) => { setPainter(name); setImage(name === settings.portrait?.provider ? (settings.portrait.model ?? "") : ""); setDone(false) }} keysOnly />
          {painter !== SIGNATURE && (painter || paints(provider)) && (
            <Field className="mt-3">
              <FieldLabel htmlFor="image">Model for portraits</FieldLabel>
              <Input id="image" value={image} maxLength={500} autoComplete="off" spellCheck={false} onChange={(event) => setImage(event.target.value)} aria-describedby="image-help" />
              <FieldDescription id="image-help">Leave it empty for the usual one.</FieldDescription>
            </Field>
          )}
        </FieldSet>
      )}

      <FieldSet>
        <FieldLegend>Their letters</FieldLegend>
        <Field>
          <FieldLabel id="pages">Most pages in a reply</FieldLabel>
          <RadioGroup value={pages} onValueChange={setPages} aria-labelledby="pages" aria-describedby="pages-help" className="flex gap-6">
            {PAGES.map((n) => (
              <Field key={n} orientation="horizontal" className="w-auto">
                <RadioGroupItem value={n} id={`pages-${n}`} />
                <FieldLabel htmlFor={`pages-${n}`}>{n}</FieldLabel>
              </Field>
            ))}
          </RadioGroup>
          <FieldDescription id="pages-help">By email and on paper. Paper is printed on both sides, and more pages can cost more postage.</FieldDescription>
        </Field>
        {settings.house && (
          <Field orientation="horizontal" className="mt-3">
            <FieldContent>
              <FieldLabel htmlFor="each">Let pen pals write to each other</FieldLabel>
              <FieldDescription id="each-help">Now and then one who lives here writes a note by hand to another. It stays in the house, so it costs no postage, and you can read it on their pages.</FieldDescription>
            </FieldContent>
            <Switch id="each" checked={each} onCheckedChange={(on) => { setEach(on); setDone(false) }} aria-describedby="each-help" />
          </Field>
        )}
        {settings.proactive && (
          <FieldGroup className="mt-3">
            <Field orientation="horizontal">
              <FieldContent>
                <FieldLabel htmlFor="alone">Let pen pals write unprompted</FieldLabel>
                <FieldDescription id="alone-help">They write on their own only when something genuinely unusual or personal happens in their day.</FieldDescription>
              </FieldContent>
              <Switch id="alone" checked={alone} onCheckedChange={(on) => { setAlone(on); setDone(false) }} aria-describedby="alone-help" />
            </Field>
            {alone && (
              <Field>
                <FieldLabel htmlFor="apart">Minimum days between unprompted letters</FieldLabel>
                <Input id="apart" type="number" inputMode="numeric" min={3} max={30} step={1} required className="max-w-28" value={apart} onChange={(event) => setApart(event.target.value)} aria-describedby="apart-help" />
                <FieldDescription id="apart-help">From 3 to 30, for each pen pal. A few random days are added, so that it feels natural.</FieldDescription>
              </Field>
            )}
            {alone && paper && (
              <Field orientation="horizontal">
                <FieldContent>
                  <FieldLabel htmlFor="on-paper">Allow unprompted letters on paper</FieldLabel>
                  <FieldDescription id="on-paper-help">Off, they come by email, and the postage stays predictable.</FieldDescription>
                </FieldContent>
                <Switch id="on-paper" checked={onPaper} onCheckedChange={(on) => { setOnPaper(on); setDone(false) }} aria-describedby="on-paper-help" />
              </Field>
            )}
          </FieldGroup>
        )}
      </FieldSet>

      {postbox && (
        <FieldSet>
          <FieldLegend>Open postbox</FieldLegend>
          <FieldGroup>
            <Field orientation="horizontal">
              <FieldContent>
                <FieldLabel htmlFor="open">Accept open letters (public postbox)</FieldLabel>
                <FieldDescription id="open-help">
                  Anyone who reads a public diary can write a pen pal a few lines there, and gets a postcard by hand back at once. Each postcard uses your
                  subscription or key. Your letters play no part in it, and your pen pals do not remember it.
                </FieldDescription>
              </FieldContent>
              <Switch id="open" checked={open} onCheckedChange={(on) => { setOpen(on); setDone(false) }} aria-describedby="open-help" />
            </Field>
            {open && (
              <Field>
                <FieldLabel htmlFor="daily">Most postcards in a day</FieldLabel>
                <Input id="daily" type="number" inputMode="numeric" min={1} max={200} step={1} required className="max-w-28" value={daily} onChange={(event) => setDaily(event.target.value)} aria-describedby="daily-help" />
                <FieldDescription id="daily-help">From 1 to 200, for all pen pals together.</FieldDescription>
              </Field>
            )}
          </FieldGroup>
        </FieldSet>
      )}

      <FieldSet>
        <FieldLegend>Keys and addresses</FieldLegend>
        <ul className="flex flex-col gap-1">
          <li>
            <Link href="/connectors" className="underline">
              Their connections
            </Link>
            : the inbox, the news, judging, and where their memory and files are kept
          </li>
          <li>
            <Link href="/address" className="underline">
              Your address
            </Link>
            : email, and post on paper
          </li>
        </ul>
      </FieldSet>

      <FieldSet>
        <FieldLegend>Letters on paper</FieldLegend>
        <FieldGroup>
          <Field orientation="horizontal" data-disabled={!ready && !paper}>
            <FieldContent>
              <FieldLabel htmlFor="paper">Answer on paper</FieldLabel>
              <FieldDescription id="paper-help">
                {ready ? "Replies to letters that came on paper are printed and posted to you." : "Paper post is not set up: it needs your postal address and a Pingen account."}
              </FieldDescription>
            </FieldContent>
            <Switch id="paper" checked={paper} disabled={!ready && !paper} onCheckedChange={(on) => { setPaper(on); setDone(false) }} aria-describedby="paper-help" />
          </Field>
          {settings.paper.auto_send !== undefined && (
            <Field orientation="horizontal">
              <FieldContent>
                <FieldLabel htmlFor="auto">Post paper letters automatically</FieldLabel>
                <FieldDescription id="auto-help">
                  {auto
                    ? "They are posted as soon as they are written, up to the number below. What waits now goes out with the next run."
                    : "A letter that is ready waits here, on the overview, until you send it or discard it. Nothing costs postage before."}
                </FieldDescription>
              </FieldContent>
              <Switch id="auto" checked={auto} onCheckedChange={(on) => { setAuto(on); setDone(false) }} aria-describedby="auto-help" />
            </Field>
          )}
          <Field>
            <FieldLabel htmlFor="cap">Most paper letters in a month</FieldLabel>
            <Input id="cap" type="number" inputMode="numeric" min={0} max={100} step={1} required className="max-w-28" value={cap} onChange={(event) => setCap(event.target.value)} aria-describedby="cap-help" />
            <FieldDescription id="cap-help">From 0 to 100, for all pen pals together.</FieldDescription>
          </Field>
          <Field orientation="horizontal">
            <FieldContent>
              <FieldLabel htmlFor="colour">Print in colour</FieldLabel>
              <FieldDescription id="colour-help">
                Blue ink and the portrait in colour. It raises the postage of the whole letter: a two-page letter to Sweden cost €2.47 instead of €2.11 on
                24 November 2026.
              </FieldDescription>
            </FieldContent>
            <Switch id="colour" checked={colour} onCheckedChange={(on) => { setColour(on); setDone(false) }} aria-describedby="colour-help" />
          </Field>
        </FieldGroup>
      </FieldSet>

      <div className="flex flex-col items-start gap-4">
        {error && <Problem title="Nothing was changed">{error}</Problem>}
        <div className="flex items-center gap-4">
          <Button type="submit" disabled={busy}>
            {busy ? "Saving" : "Save settings"}
          </Button>
          <p role="status">{done && "Saved. The next run uses them."}</p>
        </div>
      </div>
    </form>
  )
}
