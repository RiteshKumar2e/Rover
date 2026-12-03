import { useSyncExternalStore } from 'react'

/** True below the given width (default: tablet portrait). */
export function useIsNarrow(maxWidth = 768): boolean {
  const query = `(max-width: ${maxWidth - 1}px)`
  return useSyncExternalStore(
    (cb) => {
      const mql = window.matchMedia(query)
      mql.addEventListener('change', cb)
      return () => mql.removeEventListener('change', cb)
    },
    () => window.matchMedia(query).matches,
    () => false,
  )
}
