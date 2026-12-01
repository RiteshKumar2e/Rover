import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { MailCheck } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { Form } from '../../components/Form'
import { ApiError, post } from '../../services/api'
import type { Me } from '../../types/api'

const RESEND_SECONDS = 60

const ENDPOINTS = {
  // Confirm the signed-in account's email address.
  verify: { verify: '/api/auth/verify-otp', resend: '/api/auth/resend-verification' },
  // Second step of "Continue with Google": no session until the emailed code is entered.
  signin: { verify: '/api/auth/signin-code/verify', resend: '/api/auth/signin-code/resend' },
}

/**
 * "Enter the 6-digit code" popup. The code comes by email (SMTP). `sendOnOpen` asks for a fresh code
 * first (e.g. after signing in to an unverified account); otherwise the code is already on its way.
 */
export function OtpDialog({ email, isOpen, onVerified, onClose, sendOnOpen = false, onSignOut, mode = 'verify',
  signOutLabel = 'Use a different email' }: {
  email: string; isOpen: boolean; onVerified: (me: Me, next?: string) => void; onClose?: () => void
  sendOnOpen?: boolean; onSignOut?: () => void; mode?: 'verify' | 'signin'; signOutLabel?: string
}) {
  const paths = ENDPOINTS[mode]
  const qc = useQueryClient()
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(sendOnOpen ? 0 : RESEND_SECONDS)
  const sentOnOpen = useRef(false)

  useEffect(() => {
    if (cooldown <= 0) return
    const t = window.setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => window.clearTimeout(t)
  }, [cooldown])

  const resend = async () => {
    setError(null)
    try {
      await post(paths.resend)
      setInfo(`We sent a new code to ${email}.`)
      setCooldown(RESEND_SECONDS)
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : 'Could not send a new code'
      const wait = /wait (\d+)s/.exec(msg)
      if (wait) {
        setCooldown(Number(wait[1])) // a code was sent moments ago; it is still valid
        setInfo(`A code was just sent to ${email}.`)
      } else {
        setError(msg)
      }
    }
  }

  useEffect(() => {
    if (isOpen && sendOnOpen && !sentOnOpen.current) {
      sentOnOpen.current = true
      void resend()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, sendOnOpen])

  const verify = async (value = code) => {
    if (!/^\d{6}$/.test(value) || busy) return
    setBusy(true)
    setError(null)
    try {
      if (mode === 'signin') {
        const res = await post<{ me: Me; next: string }>(paths.verify, { code: value })
        qc.setQueryData(['me'], res.me)
        onVerified(res.me, res.next)
      } else {
        const me = await post<Me>(paths.verify, { code: value })
        qc.setQueryData(['me'], me)
        onVerified(me)
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not verify the code')
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  const onChange = (v: string) => {
    const digits = v.replace(/\D/g, '').slice(0, 6)
    setCode(digits)
    if (digits.length === 6) void verify(digits) // pasted or typed the full code
  }

  return (
    <Dialog isOpen={isOpen} onOpenChange={(o) => !o && onClose?.()} purpose="form" width={420}>
      <DialogHeader title={mode === 'signin' ? 'Enter your sign-in code' : 'Verify your email'} onOpenChange={onClose ? (o) => !o && onClose() : undefined} />
      <VStack gap={4} padding={4}>
        <HStack gap={3} vAlign="center">
          <Icon icon={MailCheck} size="lg" color="accent" />
          <Text>We emailed a 6-digit code to <Text weight="semibold">{email}</Text>.{' '}
            {mode === 'signin' ? 'Enter it to finish signing in.' : 'Enter it to finish.'}</Text>
        </HStack>
        <Form onSubmit={() => void verify()}>
          {error ? <Banner status="error" title={error} /> : null}
          {info && !error ? <Banner status="info" title={info} /> : null}
          <TextInput label="Verification code" value={code} onChange={onChange} width="100%" placeholder="123456"
            inputMode="numeric" autoComplete="one-time-code" hasAutoFocus isDisabled={busy}
            description="The code expires in 10 minutes. Check spam if you don't see it." />
          <Button type="submit" label={mode === 'signin' ? 'Sign in' : 'Verify email'} variant="primary" width="100%" isLoading={busy}
            isDisabled={code.length !== 6} />
        </Form>
        <HStack gap={2} hAlign="between" vAlign="center" wrap="wrap">
          <Button label={cooldown > 0 ? `Resend code in ${cooldown}s` : 'Resend code'} variant="ghost" size="sm"
            isDisabled={cooldown > 0} onClick={() => void resend()} />
          {onSignOut ? <Button label={signOutLabel} variant="ghost" size="sm" onClick={onSignOut} /> : null}
        </HStack>
      </VStack>
    </Dialog>
  )
}
