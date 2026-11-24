import { useState } from "react"

import { Page } from "@/components/page"
import { Button } from "@/components/ui/button"
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { api } from "@/lib/api"
import { go } from "@/lib/router"
import { useAction } from "@/lib/use-load"

export function Login() {
  const [password, setPassword] = useState("")
  const { busy, error, act } = useAction()
  return (
    <Page title="Sign in">
      <form
        className="max-w-sm"
        onSubmit={(event) => {
          event.preventDefault()
          act(() => api("login", { password }).then(() => go("/", "replace")))
        }}
      >
        <FieldGroup>
          <Field data-invalid={!!error}>
            <FieldLabel htmlFor="password">The password you chose when you installed this</FieldLabel>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              autoFocus
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-invalid={!!error}
              aria-describedby="password-error"
            />
            <FieldError id="password-error">{error}</FieldError>
          </Field>
          <Button type="submit" disabled={busy} className="self-start">
            {busy ? "Signing in" : "Sign in"}
          </Button>
        </FieldGroup>
      </form>
    </Page>
  )
}
