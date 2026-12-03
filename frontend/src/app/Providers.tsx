import { useState, type ReactNode } from 'react'
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { LinkProvider } from '@astryxdesign/core/Link'
import { LayerProvider } from '@astryxdesign/core/Layer'
// Registers the toast viewport that LayerProvider mounts (toasts are used across the dashboard).
import '@astryxdesign/core/Toast'
import { shouldRetry, retryDelay } from '../services/polling'
import { ApiError } from '../services/api'
import { markSessionExpired } from './sessionNotice'
import { RouterLink } from './RouterLink'
import { SessionProvider } from './session'
import { ThemeModeProvider } from './themeMode'

export function makeQueryClient() {
  // A 401 on any request means the session ended elsewhere (expired, revoked, signed out in
  // another tab). Drop the user once; protected pages unmount and redirect to sign-in.
  const onAuthError = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401 && client.getQueryData(['me'])) {
      markSessionExpired()
      void client.cancelQueries()
      client.setQueryData(['me'], null)
    }
  }
  const client: QueryClient = new QueryClient({
    // Session expired or revoked elsewhere: drop the cached user so protected pages redirect
    // to sign-in instead of showing a wall of errors.
    queryCache: new QueryCache({ onError: onAuthError }),
    mutationCache: new MutationCache({ onError: onAuthError }),
    defaultOptions: {
      queries: {
        retry: shouldRetry,
        retryDelay,
        refetchOnWindowFocus: false,
      },
    },
  })
  return client
}

/** App-wide providers. Used by main.tsx and by tests (with a memory router around them). */
export function Providers({ children, client }: { children: ReactNode; client?: QueryClient }) {
  const [qc] = useState(() => client ?? makeQueryClient())
  return (
    <QueryClientProvider client={qc}>
      <ThemeModeProvider>
        <LayerProvider>
          <LinkProvider component={RouterLink}>
            <SessionProvider>{children}</SessionProvider>
          </LinkProvider>
        </LayerProvider>
      </ThemeModeProvider>
    </QueryClientProvider>
  )
}
