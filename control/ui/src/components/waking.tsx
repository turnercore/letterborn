import { Spinner } from "@/components/ui/spinner"

export function Waking() {
  return (
    <p role="status" className="flex items-center gap-3 text-muted-foreground">
      <Spinner aria-hidden="true" />
      Knocking on their door. A sleeping home can take a minute to answer.
    </p>
  )
}
