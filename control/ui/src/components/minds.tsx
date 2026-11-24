import { Field, FieldContent, FieldDescription, FieldLabel } from "@/components/ui/field"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import type { Settings } from "@/lib/api"
import { hasKey, KEYS, PAINTERS, paints, PROVIDERS, SIGNATURE, SUBSCRIPTIONS } from "@/lib/words"

type Props = {
  settings: Settings
  value: string
  onChange: (name: string) => void
  disabled?: boolean
  /** Where no key can be given, what has none cannot be chosen. */
  keysOnly?: boolean
}

const id = (group: string, name: string) => `${group}-${name || "mind"}`

function Choice({ group, name, title, text, disabled }: { group: string; name: string; title: string; text: string; disabled?: boolean }) {
  return (
    <Field orientation="horizontal" data-disabled={disabled}>
      {/* The value may not be empty. */}
      <RadioGroupItem value={name || "mind"} id={id(group, name)} disabled={disabled} aria-describedby={`${id(group, name)}-text`} />
      <FieldContent>
        <FieldLabel htmlFor={id(group, name)}>{title}</FieldLabel>
        <FieldDescription id={`${id(group, name)}-text`}>{disabled ? "Connect its key first, under their mind" : text}</FieldDescription>
      </FieldContent>
    </Field>
  )
}

/** Who thinks and writes. */
export function Minds({ settings, value, onChange, disabled, keysOnly }: Props) {
  const missing = (name: string) => !!keysOnly && !hasKey(settings, name) && name !== settings.provider.name
  const groups: [string, string[][]][] = [
    ["Use your existing subscription", SUBSCRIPTIONS],
    ["Or pay for what they use, with an API key", KEYS],
  ]
  if (!PROVIDERS.some(([name]) => name === value)) groups.push(["Set from outside the panel", [[value, value, "Not one of the above"]]])
  return (
    <RadioGroup value={value} onValueChange={onChange} disabled={disabled} aria-label="Writer" className="gap-7">
      {groups.map(([heading, choices]) => (
        <div key={heading} role="group" aria-label={heading} className="flex flex-col gap-3">
          <p className="font-semibold" aria-hidden="true">
            {heading}
          </p>
          {choices.map(([name, title, text]) => (
            <Choice key={name} group="provider" name={name} title={title} text={text} disabled={missing(name)} />
          ))}
        </div>
      ))}
    </RadioGroup>
  )
}

/** Who paints the portraits: "" is the writer, if it can. */
export function Painters({ settings, mind, value, onChange, disabled, keysOnly }: Props & { mind: string }) {
  const missing = (name: string) => !!keysOnly && !hasKey(settings, name) && name !== settings.portrait?.provider
  const title = PROVIDERS.find(([name]) => name === mind)?.[1] ?? mind
  return (
    <RadioGroup value={value || (paints(mind) ? "mind" : SIGNATURE)} onValueChange={(name) => onChange(name === "mind" ? "" : name)} disabled={disabled} aria-label="Portrait maker">
      {paints(mind) && <Choice group="painter" name="" title="The same as the writer" text={`${title} paints as well`} />}
      {PAINTERS.filter(([name]) => name !== mind || name === value).map(([name, title, text]) => (
        <Choice key={name} group="painter" name={name} title={title} text={text} disabled={missing(name)} />
      ))}
      <Choice group="painter" name={SIGNATURE} title="Signature only" text="No portrait, only the signature under their letters" />
    </RadioGroup>
  )
}
