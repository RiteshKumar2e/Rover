import { useQuery } from '@tanstack/react-query'
import { Button } from '@astryxdesign/core/Button'
import { Divider } from '@astryxdesign/core/Divider'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { get } from '../../services/api'

const PROVIDERS = [
  { id: 'github', label: 'Continue with GitHub' },
  { id: 'google', label: 'Continue with Google' },
] as const

export const OAUTH_ERRORS: Record<string, string> = {
  oauth_not_configured: 'That sign-in method isn’t set up on this Rover installation.',
  oauth_cancelled: 'Sign-in was cancelled.',
  not_invited: 'Rover is in private beta and this account is not on the invite list. Ask the operator for an invite.',
  oauth_state: 'The sign-in link expired or was opened in another browser. Please try again.',
  oauth_failed: 'We couldn’t complete sign-in with that provider. Make sure your account has a verified email and try again.',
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
      {PROVIDERS.map((p) => (
        <Button key={p.id} label={p.label} width="100%" isLoading={providers.isLoading}
          isDisabled={!enabled[p.id]}
          href={enabled[p.id] ? `/api/auth/oauth/${p.id}/start?next=${encodeURIComponent(next)}` : undefined} />
      ))}
      {missing.length ? (
        <Text type="supporting">{missing.map((p) => p.label.replace('Continue with ', '')).join(' and ')} sign-in isn’t configured on this installation yet.</Text>
      ) : null}
      <Divider label="or" />
    </VStack>
  )
}
