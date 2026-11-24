import type { ComponentProps } from "react"

import { go } from "@/lib/router"

/** A link inside the panel. */
export function Link({ href, onClick, ...props }: ComponentProps<"a"> & { href: string }) {
  return (
    <a
      href={href}
      onClick={(event) => {
        onClick?.(event)
        if (href.startsWith("#") || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return
        event.preventDefault()
        go(href)
      }}
      {...props}
    />
  )
}
