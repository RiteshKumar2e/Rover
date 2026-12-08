import { useQuery } from '@tanstack/react-query'
import { Button } from '@astryxdesign/core/Button'
import { Divider } from '@astryxdesign/core/Divider'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { get } from '../../services/api'

function GitHubIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
    </svg>
  )
}

function GoogleIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24z" />
      <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14z" />
      <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96z" />
    </svg>
  )
}

const PROVIDERS = [
  { id: 'github', label: 'Continue with GitHub', icon: <GitHubIcon /> },
  { id: 'google', label: 'Continue with Google', icon: <GoogleIcon /> },
] as const

export const OAUTH_ERRORS: Record<string, string> = {
  oauth_not_configured: 'That sign-in method isn’t set up on this Rover installation.',
  oauth_cancelled: 'Sign-in was cancelled.',
  suspended: 'This account is suspended. Contact support if you think this is a mistake.',
  not_invited: 'Rover is in private beta and this account is not on the invite list. Ask the operator for an invite.',
  oauth_state: 'The sign-in link expired or was opened in another browser. Please try again.',
  oauth_unverified: 'That account’s email address isn’t verified with the provider. Verify it there, or sign up with email and password.',
  oauth_failed: 'We couldn’t complete sign-in with that provider. Please try again in a moment, or use email and password.',
}

/** Real OAuth redirects; buttons are disabled (with a reason) when a provider isn't configured. */
export function OAuthButtons({ next }: { next: string }) {
  const providers = useQuery({
    queryKey: ['auth-providers'],
    queryFn: () => get<{ oauth: Record<string, boolean> }>('/api/auth/providers'),
    staleTime: 300_000,
  })
  const enabled = providers.data?.oauth ?? {}
  const missing = PROVIDERS.filter((p) => providers.data && !enabled[p.id])
  return (
    <VStack gap={3}>
      <VStack gap={2}>
        {PROVIDERS.map((p) => (
          <Button
            key={p.id}
            label={p.label}
            variant="secondary"
            width="100%"
            icon={p.icon}
            isLoading={providers.isLoading}
            isDisabled={!enabled[p.id]}
            href={enabled[p.id] ? `/api/auth/oauth/${p.id}/start?next=${encodeURIComponent(next)}` : undefined}
          />
        ))}
      </VStack>
      {missing.length ? (
        <Text type="supporting" size="sm">
          {missing.map((p) => p.label.replace('Continue with ', '')).join(' and ')} sign-in isn’t configured on this installation yet.
        </Text>
      ) : null}
      <Divider label="or" />
    </VStack>
  )
}
