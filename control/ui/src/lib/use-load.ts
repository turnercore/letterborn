import { useCallback, useEffect, useRef, useState, type SetStateAction } from "react"

import { api, ApiError } from "@/lib/api"
import { go } from "@/lib/router"

/** Loads from the API, keeps what it had while loading again, and goes to sign-in when that is needed. */
export function useLoad<T>(path: string) {
  const [data, set] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const turn = useRef(0)
  const load = useCallback(async () => {
    const mine = ++turn.current
    try {
      const found = await api<T>(path)
      if (mine !== turn.current) return
      set(found)
      setError(null)
    } catch (problem) {
      if (mine !== turn.current) return
      if ((problem as ApiError).status === 401) go("/login", "replace")
      setError(problem as ApiError)
    }
  }, [path])
  // What is known now is newer than anything still being loaded.
  const setData = useCallback((now: SetStateAction<T | null>) => {
    turn.current++
    set(now)
  }, [])
  useEffect(() => {
    load()
  }, [load])
  return { data, error, load, setData }
}

/** Runs an action once at a time and remembers why it failed. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const act = async (action: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (problem) {
      if ((problem as ApiError).status === 401) go("/login", "replace")
      setError((problem as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, act }
}

/** Calls again after a pause for as long as `on` is true. */
export function useRepeat(on: boolean, every: number, call: () => Promise<void>) {
  useEffect(() => {
    if (!on) return
    let timer: number
    let stopped = false
    const again = () => {
      timer = window.setTimeout(async () => {
        await call()
        if (!stopped) again()
      }, every)
    }
    again()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [on, every, call])
}
