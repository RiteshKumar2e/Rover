import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { Controller, useForm, type Control, type FieldValues, type Path } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useQueryClient } from '@tanstack/react-query'
import { HStack } from '@astryxdesign/core/HStack'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Center } from '@astryxdesign/core/Center'
import { Heading } from '@astryxdesign/core/Heading'
import { Link } from '@astryxdesign/core/Link'
import { Spinner } from '@astryxdesign/core/Spinner'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { takeSessionNotice } from '../../app/sessionNotice'
import { Form } from '../../components/Form'
import { PasswordInput, PasswordRequirements } from '../../components/PasswordInput'
import { RoverLogo } from '../../components/RoverLogo'
import {
  emailSchema, loginSchema, registerSchema, resetSchema, type LoginValues, type RegisterValues, type ResetValues,
} from '../../features/auth/schemas'
import { ApiError, post } from '../../services/api'
import type { Me } from '../../types/api'
import { usePageMeta } from '../../hooks/usePageMeta'
import { VisuallyHidden } from '@astryxdesign/core/VisuallyHidden'
import { ConsentBanner } from '../../features/consent'
import { TURNSTILE_SITE_KEY, Turnstile } from '../../features/auth/Turnstile'
import { OAUTH_ERRORS, OAuthButtons } from '../../features/auth/OAuthButtons'

function AuthCard({ title, subtitle, children, footer }: {
  title: string; subtitle?: string; children: ReactNode; footer?: ReactNode
}) {
  return (
    <div className="rover-auth-shell rover-canvas-grid">
      <ConsentBanner />
      <Center minHeight="100dvh" padding={4}>
        <VStack gap={6} width="100%" maxWidth={420}>
          <HStack hAlign="center">
            <Link href="/" label="Rover home"><RoverLogo /></Link>
          </HStack>
          <div className="rover-auth-card">
            <VStack gap={5} padding={6}>
              <VStack gap={1.5}>
                <Heading level={1} type="display-3">{title}</Heading>
                {subtitle ? <Text color="secondary">{subtitle}</Text> : null}
              </VStack>
              {children}
            </VStack>
          </div>
          <VStack gap={2} hAlign="center">
            {footer}
            <HStack gap={4} wrap="wrap" hAlign="center">
              <Link href="/docs" color="secondary">Docs</Link>
              <Link href="/status" color="secondary">Status</Link>
              <Link href="/legal/terms" color="secondary">Terms</Link>
              <Link href="/legal/privacy" color="secondary">Privacy</Link>
            </HStack>
          </VStack>
        </VStack>
      </Center>
    </div>
  )
}

function Field<T extends FieldValues>({ control, name, label, type = 'text', autoComplete, placeholder, showRules = false }: {
  control: Control<T>; name: Path<T>; label: string; type?: 'text' | 'email' | 'password'; autoComplete?: string
  placeholder?: string; showRules?: boolean
}) {
  return (
    <Controller
      control={control}
      name={name}
      render={({ field, fieldState }) => type === 'password' ? (
        <VStack gap={2}>
          <PasswordInput
            label={label}
            value={(field.value as string | undefined) ?? ''}
            onChange={field.onChange}
            htmlName={name}
            placeholder={placeholder}
            autoComplete={autoComplete === 'new-password' ? 'new-password' : 'current-password'}
            status={fieldState.error ? { type: 'error', message: fieldState.error.message } : undefined}
          />
          {showRules ? <PasswordRequirements value={(field.value as string | undefined) ?? ''} /> : null}
        </VStack>
      ) : (
        <TextInput
          label={label}
          type={type}
          value={(field.value as string | undefined) ?? ''}
          onChange={field.onChange}
          htmlName={name}
          placeholder={placeholder}
          autoComplete={autoComplete}
          width="100%"
          status={fieldState.error ? { type: 'error', message: fieldState.error.message } : undefined}
        />
      )}
    />
  )
}

/** Honeypot input (hidden from people and assistive tech) + optional Turnstile token. */
function useAntiSpam() {
  const [website, setWebsite] = useState('')
  const [captcha, setCaptcha] = useState<string | null>(null)
  const onToken = useCallback((t: string | null) => setCaptcha(t), [])
  const fields = (
    <>
      <VisuallyHidden>
        <label aria-hidden="true">
          Website
          <input type="text" name="website" tabIndex={-1} autoComplete="off" value={website}
            onChange={(e) => setWebsite(e.target.value)} />
        </label>
      </VisuallyHidden>
      <Turnstile onToken={onToken} />
    </>
  )
  return { payload: { website, captcha_token: captcha }, ready: !TURNSTILE_SITE_KEY || !!captcha, fields }
}

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : 'Something went wrong. Try again.'
}

function safeNext(next: string | null): string {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard'
}

export function LoginPage() {
  usePageMeta('Sign in', 'Sign in to your Rover account.')
  const { me } = useSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState<string | null>(null)
  const [notice] = useState(takeSessionNotice)
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: '', password: '' } })
  if (me) return <Navigate to={safeNext(params.get('next'))} replace />
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      const data = await post<Me>('/api/auth/login', values)
      qc.setQueryData(['me'], data)
      navigate(safeNext(params.get('next')))
    } catch (e) {
      setError(errorText(e))
    }
  })
  return (
    <AuthCard title="Sign in" subtitle="Welcome back to Rover."
      footer={<Text color="secondary">New to Rover? <Link href="/register">Create an account</Link></Text>}>
      <OAuthButtons next={safeNext(params.get('next'))} />
      <Form onSubmit={submit}>
        {params.get('error') && OAUTH_ERRORS[params.get('error') as string] ? (
          <Banner status="error" title={OAUTH_ERRORS[params.get('error') as string]} />
        ) : null}
        {params.get('reset') ? <Banner status="success" title="Password updated. Sign in with your new password." /> : null}
        {notice ? <Banner status="info" title={notice} /> : null}
        {error ? <Banner status="error" title={error} /> : null}
        <Field control={form.control} name="email" label="Email" type="email" autoComplete="email" placeholder="you@company.com" />
        <Field control={form.control} name="password" label="Password" type="password" autoComplete="current-password" placeholder="Enter your password" />
        <Button type="submit" label="Sign in" variant="primary" isLoading={form.formState.isSubmitting} width="100%" />
        <HStack hAlign="end">
          <Link href="/forgot-password">Forgot your password?</Link>
        </HStack>
      </Form>
    </AuthCard>
  )
}

export function RegisterPage() {
  usePageMeta('Create your account', 'Create a Rover account and deploy from Git in minutes.')
  const { me } = useSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const spam = useAntiSpam()
  const form = useForm<RegisterValues>({ resolver: zodResolver(registerSchema),
    defaultValues: { name: '', email: '', password: '' } })
  if (me) return <Navigate to="/dashboard" replace />
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      const data = await post<Me>('/api/auth/register', { ...values, ...spam.payload })
      qc.setQueryData(['me'], data)
      navigate('/dashboard')
    } catch (e) {
      setError(errorText(e))
    }
  })
  return (
    <AuthCard title="Create your account" subtitle="Deploy from Git in a few minutes."
      footer={<Text color="secondary">Already have an account? <Link href="/login">Sign in</Link></Text>}>
      <OAuthButtons next="/dashboard" />
      <Form onSubmit={submit}>
        {error ? <Banner status="error" title={error} /> : null}
        <Field control={form.control} name="name" label="Name" autoComplete="name" placeholder="Ada Lovelace" />
        <Field control={form.control} name="email" label="Email" type="email" autoComplete="email" placeholder="you@company.com" />
        <Field control={form.control} name="password" label="Password" type="password" autoComplete="new-password" placeholder="Create a strong password" showRules />
        {spam.fields}
        <Text type="supporting">By creating an account you agree to the <Link href="/legal/terms">Terms</Link> and <Link href="/legal/privacy">Privacy Policy</Link>.</Text>
        <Button type="submit" label="Create account" variant="primary" isLoading={form.formState.isSubmitting} width="100%"
          isDisabled={!spam.ready} />
      </Form>
    </AuthCard>
  )
}

export function VerifyEmailPage() {
  usePageMeta('Verify email')
  const [params] = useSearchParams()
  const qc = useQueryClient()
  const token = params.get('token')
  const [state, setState] = useState<'working' | 'done' | 'error'>(token ? 'working' : 'error')
  const [message, setMessage] = useState(token ? '' : 'This verification link is incomplete.')
  const started = useRef(false)
  useEffect(() => {
    if (started.current || !token) return
    started.current = true
    post('/api/auth/verify-email', { token })
      .then(() => {
        setState('done')
        return qc.invalidateQueries({ queryKey: ['me'] })
      })
      .catch((e) => {
        setState('error')
        setMessage(errorText(e))
      })
  }, [token, qc])
  return (
    <AuthCard title="Email verification">
      {state === 'working' ? <Spinner label="Verifying your email" /> : state === 'done' ? (
        <VStack gap={4}>
          <Banner status="success" title="Your email is verified" description="You can now deploy services." />
          <Button label="Go to dashboard" variant="primary" href="/dashboard" />
        </VStack>
      ) : (
        <VStack gap={4}>
          <Banner status="error" title="Could not verify your email" description={message} />
          <Text color="secondary">Sign in and use “Resend email” on the dashboard to get a new link.</Text>
        </VStack>
      )}
    </AuthCard>
  )
}

export function ForgotPasswordPage() {
  usePageMeta('Reset password')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const spam = useAntiSpam()
  const form = useForm<{ email: string }>({ resolver: zodResolver(emailSchema), defaultValues: { email: '' } })
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      await post('/api/auth/forgot-password', { ...values, ...spam.payload })
      setSent(true)
    } catch (e) {
      setError(errorText(e))
    }
  })
  return (
    <AuthCard title="Reset your password" subtitle="We'll email you a link to choose a new one."
      footer={<Link href="/login">Back to sign in</Link>}>
      {sent ? (
        <Banner status="success" title="Check your email"
          description="If an account exists for that address, a reset link is on its way. It expires in 1 hour." />
      ) : (
        <Form onSubmit={submit}>
          {error ? <Banner status="error" title={error} /> : null}
          <Field control={form.control} name="email" label="Email" type="email" autoComplete="email" placeholder="you@company.com" />
          {spam.fields}
          <Button type="submit" label="Send reset link" variant="primary" isLoading={form.formState.isSubmitting} width="100%"
            isDisabled={!spam.ready} />
        </Form>
      )}
    </AuthCard>
  )
}

export function ResetPasswordPage() {
  usePageMeta('Choose a new password')
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const form = useForm<ResetValues>({ resolver: zodResolver(resetSchema), defaultValues: { password: '', confirm: '' } })
  const token = params.get('token')
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      await post('/api/auth/reset-password', { token, password: values.password })
      navigate('/login?reset=1')
    } catch (e) {
      setError(errorText(e))
    }
  })
  return (
    <AuthCard title="Choose a new password" subtitle="This signs you out on all devices.">
      {!token ? <Banner status="error" title="This reset link is incomplete." /> : (
        <Form onSubmit={submit}>
          {error ? <Banner status="error" title={error} /> : null}
          <Field control={form.control} name="password" label="New password" type="password" autoComplete="new-password" placeholder="Create a new password" showRules />
          <Field control={form.control} name="confirm" label="Confirm password" type="password" autoComplete="new-password" placeholder="Re-enter your new password" />
          <Button type="submit" label="Update password" variant="primary" isLoading={form.formState.isSubmitting} width="100%" />
        </Form>
      )}
    </AuthCard>
  )
}
