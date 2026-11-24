import { useSyncExternalStore } from "react"

const subscribe = (changed: () => void) => {
  window.addEventListener("popstate", changed)
  return () => window.removeEventListener("popstate", changed)
}

export const usePath = () => useSyncExternalStore(subscribe, () => window.location.pathname)

export function go(path: string, how: "push" | "replace" = "push") {
  window.history[how === "push" ? "pushState" : "replaceState"](null, "", path)
  window.dispatchEvent(new PopStateEvent("popstate"))
  window.scrollTo(0, 0)
}
