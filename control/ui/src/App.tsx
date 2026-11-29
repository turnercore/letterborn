import type { ReactNode } from "react"

import { Link } from "@/components/link"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import { go, usePath } from "@/lib/router"
import { useAction } from "@/lib/use-load"
import { AddressPage } from "@/pages/address"
import { BirthPage } from "@/pages/birth"
import { ConnectorsPage } from "@/pages/connectors"
import { HomePage } from "@/pages/home"
import { LetterPage } from "@/pages/letter"
import { Login } from "@/pages/login"
import { MindPage } from "@/pages/mind"
import { OverviewPage } from "@/pages/overview"
import { PenpalPage } from "@/pages/penpal"
import { SettingsPage } from "@/pages/settings"
import { UnsortedPage } from "@/pages/unsorted"
import { Welcome } from "@/pages/welcome"
import wordmark from "@/wordmark.svg"

const PAGES: Record<string, ReactNode> = {
  "/": <OverviewPage />,
  "/login": <Login />,
  "/welcome": <Welcome />,
  "/home": <HomePage />,
  "/mind": <MindPage />,
  "/connectors": <ConnectorsPage />,
  "/address": <AddressPage />,
  "/birth": <BirthPage />,
  "/letter": <LetterPage />,
  "/settings": <SettingsPage />,
  "/unsorted": <UnsortedPage />,
}
const PANEL = [
  ["/", "Overview"],
  ["/settings", "Settings"],
] as const

export default function App() {
  const path = usePath()
  const { busy, error, act } = useAction()
  const panel = PANEL.some(([href]) => href === path) || path === "/unsorted" || path.startsWith("/penpals/")
  return (
    <div className="mx-auto flex min-h-svh w-full max-w-5xl flex-col gap-10 px-5 py-6 sm:px-8 sm:py-8">
      <header className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
        <Link href="/" className="rounded-sm" aria-label="Letterborn, overview">
          <img src={wordmark} alt="" className="h-9" />
        </Link>
        {panel && (
          <nav aria-label="Panel" className="flex gap-6">
            {PANEL.map(([href, name]) => (
              <Link
                key={href}
                href={href}
                aria-current={href === path ? "page" : undefined}
                className="py-1 underline-offset-8 hover:underline aria-[current=page]:font-semibold aria-[current=page]:underline"
              >
                {name}
              </Link>
            ))}
          </nav>
        )}
      </header>
      <main key={path} className="flex flex-1 flex-col gap-8">
        {path.startsWith("/penpals/") ? <PenpalPage key={path} /> : (PAGES[path] ?? PAGES["/"])}
      </main>
      {path !== "/login" && (
        <footer className="flex flex-wrap items-center justify-end gap-4">
          {error && <p role="alert">You are still signed in. {error}</p>}
          <Button variant="ghost" className="-mr-4" disabled={busy} onClick={() => act(() => api("logout", {}).then(() => go("/login")))}>
            Sign out
          </Button>
        </footer>
      )}
    </div>
  )
}
