import { useEffect, useRef, type ReactNode } from "react"

let first = true

/** Names the page for the window and, after the first one, moves the keyboard and screen reader to its heading. */
export function Page({ title, children }: { title: string; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (!first) heading.current?.focus()
    first = false
  }, [])
  useEffect(() => {
    document.title = `${title}, Letterborn`
  }, [title])
  return (
    <>
      <h1 ref={heading} tabIndex={-1} className="text-3xl leading-tight font-semibold sm:text-4xl">
        {title}
      </h1>
      {children}
    </>
  )
}
