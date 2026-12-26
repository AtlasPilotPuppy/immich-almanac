import * as React from "react"

const QUERY = "(max-width: 767px)"

export function useIsMobile() {
  return React.useSyncExternalStore(
    (changed) => {
      const list = window.matchMedia(QUERY)
      list.addEventListener("change", changed)
      return () => list.removeEventListener("change", changed)
    },
    () => window.matchMedia(QUERY).matches,
    () => false
  )
}
