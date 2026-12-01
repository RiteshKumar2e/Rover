import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link as RouterLink, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { Controller, useForm, type Control, type FieldValues, type Path } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { HStack } from '@astryxdesign/core/HStack'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Link } from '@astryxdesign/core/Link'
import { Spinner } from '@astryxdesign/core/Spinner'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../../app/session'
import { takeSessionNotice } from '../../app/sessionNotice'
import { Form } from '../../components/Form'
import { PasswordInput, PasswordRequirements } from '../../components/PasswordInput'
import { RoverWordmark } from '../../components/RoverLogo'
import {
  emailSchema, loginSchema, registerSchema, resetSchema, type LoginValues, type RegisterValues, type ResetValues,
} from '../../features/auth/schemas'
import { ApiError, get, post } from '../../services/api'
import type { Me } from '../../types/api'
import { usePageMeta } from '../../hooks/usePageMeta'
import { VisuallyHidden } from '@astryxdesign/core/VisuallyHidden'
import { ConsentBanner } from '../../features/consent'
import { TURNSTILE_SITE_KEY, Turnstile, type TurnstileAction } from '../../features/auth/Turnstile'
import { OtpDialog } from '../../features/auth/OtpDialog'
import { OAUTH_ERRORS, OAuthButtons } from '../../features/auth/OAuthButtons'

function AuthCard({ title, subtitle, children, footer }: {
  title: string; subtitle?: string; children: ReactNode; footer?: ReactNode
}) {
  return (
    <div className="auth">
      <div className="auth__form">
        <ConsentBanner />
        <header className="auth__top">
          <RouterLink to="/" aria-label="Rover home"><RoverWordmark /></RouterLink>
          {footer ? <div className="auth__alt">{footer}</div> : null}
        </header>
        <main className="auth__body">
          <div className="auth__card">
            <h1 className="auth__title">{title}</h1>
            {subtitle ? <p className="auth__sub">{subtitle}</p> : <div style={{ height: 24 }} />}
            <VStack gap={5}>{children}</VStack>
          </div>
        </main>
        <nav className="auth__legal" aria-label="Legal and help">
          <RouterLink to="/docs">Docs</RouterLink>
          <RouterLink to="/status">Status</RouterLink>
          <RouterLink to="/legal/terms">Terms</RouterLink>
          <RouterLink to="/legal/privacy">Privacy</RouterLink>
        </nav>
      </div>
      <aside className="auth__aside" aria-hidden="true">
        <RoverWordmark />
        <div>
          <p className="auth__quote">One commit in. <span>One running service out, with every step on the record.</span></p>
          <ol className="auth__steps">
            <li><em>01</em>Connect a repository<code>main</code></li>
            <li><em>02</em>Build on an isolated worker<code>BuildKit</code></li>
            <li><em>03</em>Pass the health check<code>GET /healthz</code></li>
            <li><em>04</em>Serve traffic<code>live</code></li>
          </ol>
        </div>
        <p className="auth__foot">Rover · infrastructure, made visible</p>
      </aside>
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

/**
 * Honeypot input (hidden from people and assistive tech) + Turnstile when the backend requires it.
 * The backend is the authority (`turnstile` in /api/auth/providers); the button never goes silently
 * dead. `blocker()` returns the message to show when a submit can't go out yet.
 */
function useAntiSpam(action: TurnstileAction) {
  const [website, setWebsite] = useState('')
  const [resetKey, setResetKey] = useState(0)
  const [captcha, setCaptcha] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const providers = useQuery({
    queryKey: ['auth-providers'],
    queryFn: () => get<{ turnstile?: boolean; oauth: Record<string, boolean> }>('/api/auth/providers'),
    staleTime: 300_000,
  })
  const required = !!TURNSTILE_SITE_KEY && providers.data?.turnstile === true
  const onToken = useCallback((t: string | null) => { setCaptcha(t); if (t) setFailed(false) }, [])
  const onError = useCallback(() => setFailed(true), [])
  const fields = (
    <>
      <VisuallyHidden>
        <label aria-hidden="true">
          Website
          <input type="text" name="website" tabIndex={-1} autoComplete="off" value={website}
            onChange={(e) => setWebsite(e.target.value)} />
        </label>
      </VisuallyHidden>
      <Turnstile onToken={onToken} onError={onError} action={action} resetKey={resetKey} enabled={required} />
      {required && failed ? (
        <Banner status="error" title="The human check couldn’t load"
          description="Reload the page and try again. If it keeps failing, the Turnstile site key may not allow this domain." />
      ) : null}
    </>
  )
  const blocker = () => (required && !captcha
    ? failed ? 'The human check couldn’t load. Reload the page and try again.' : 'Complete the human check above, then try again.'
    : null)
  // Each token is single-use: after any submit that used it, get a fresh one for the next try.
  const reset = useCallback(() => { if (required) setResetKey((k) => k + 1) }, [required])
  return { payload: { website, captcha_token: captcha }, blocker, fields, reset }
}

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : 'Something went wrong. Try again.'
}

function safeNext(next: string | null): string {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard'
}

export function LoginPage() {
  usePageMeta('Sign in', 'Sign in to your Rover account.')
  const { me, logout } = useSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState<string | null>(null)
  const [notice] = useState(takeSessionNotice)
  // Signed in but the email isn't verified yet: finish with the emailed code before continuing.
  const [verifyFor, setVerifyFor] = useState<string | null>(null)
  // "Continue with Google" came back: the provider said yes, now the emailed code finishes sign-in.
  const signinCode = params.get('signin') === 'code'
  const pending = useQuery({
    queryKey: ['signin-code'], enabled: signinCode && !me, retry: false, staleTime: Infinity,
    queryFn: () => get<{ email: string; provider: string }>('/api/auth/signin-code'),
  })
  const [after, setAfter] = useState<string | null>(null)
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { email: '', password: '' } })
  if (me && !verifyFor) return <Navigate to={after ?? safeNext(params.get('next'))} replace />
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    try {
      const data = await post<Me>('/api/auth/login', values)
      if (!data.user.email_verified) setVerifyFor(data.user.email)
      qc.setQueryData(['me'], data)
      if (data.user.email_verified) navigate(safeNext(params.get('next')))
    } catch (e) {
      setError(errorText(e))
    }
  })
  return (
    <AuthCard title="Sign in" subtitle="Pick up where your last deploy left off."
      footer={<>New to Rover? <Link href="/register">Create an account</Link></>}>
      <OAuthButtons next={safeNext(params.get('next'))} />
      <Form onSubmit={submit}>
        {params.get('error') && OAUTH_ERRORS[params.get('error') as string] ? (
          <Banner status="error" title={OAUTH_ERRORS[params.get('error') as string]} />
        ) : null}
        {params.get('reset') ? <Banner status="success" title="Password updated. Sign in with your new password." /> : null}
        {notice ? <Banner status="info" title={notice} /> : null}
        {signinCode && pending.isError ? (
          <Banner status="warning" title={pending.error instanceof ApiError ? pending.error.message : 'This sign-in expired. Start again.'} />
        ) : null}
        {error ? <Banner status="error" title={error} /> : null}
        <Field control={form.control} name="email" label="Email" type="email" autoComplete="email" placeholder="you@company.com" />
        <Field control={form.control} name="password" label="Password" type="password" autoComplete="current-password" placeholder="Enter your password" />
        <Button type="submit" label="Sign in" variant="primary" isLoading={form.formState.isSubmitting} width="100%" />
        <HStack hAlign="end">
          <Link href="/forgot-password">Forgot your password?</Link>
        </HStack>
      </Form>
      {signinCode && pending.data && !me ? (
        <OtpDialog isOpen mode="signin" email={pending.data.email} onVerified={(_me, next) => setAfter(next ?? '/dashboard')}
          signOutLabel="Cancel" onSignOut={async () => {
            await post('/api/auth/signin-code/cancel').catch(() => undefined)
            qc.removeQueries({ queryKey: ['signin-code'] })
            navigate('/login', { replace: true })
          }} />
      ) : null}
      {verifyFor ? (
        <OtpDialog isOpen email={verifyFor} sendOnOpen onVerified={() => navigate(safeNext(params.get('next')))}
          onSignOut={async () => { await logout(); setVerifyFor(null) }} />
      ) : null}
    </AuthCard>
  )
}

export function RegisterPage() {
  usePageMeta('Create your account', 'Create a Rover account and deploy from Git in minutes.')
  const { me, logout } = useSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const [verifyFor, setVerifyFor] = useState<string | null>(null)
  const spam = useAntiSpam('signup')
  const form = useForm<RegisterValues>({ resolver: zodResolver(registerSchema),
    defaultValues: { name: '', email: '', password: '' } })
  if (me && !verifyFor) return <Navigate to="/dashboard" replace />
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    const blocked = spam.blocker()
    if (blocked) { setError(blocked); return }
    try {
      const data = await post<Me>('/api/auth/register', { ...values, ...spam.payload })
      // The account exists; the emailed code finishes it. Verified accounts (none today) skip the popup.
      if (!data.user.email_verified) setVerifyFor(data.user.email)
      qc.setQueryData(['me'], data)
      if (data.user.email_verified) navigate('/dashboard')
    } catch (e) {
      setError(errorText(e))
      spam.reset()
    }
  })
  return (
    <AuthCard title="Create your account" subtitle="Free plan, no card. Connect a repository and deploy in a few minutes."
      footer={<>Have an account? <Link href="/login">Sign in</Link></>}>
      <OAuthButtons next="/dashboard" />
      <Form onSubmit={submit}>
        {error ? <Banner status="error" title={error} /> : null}
        <Field control={form.control} name="name" label="Name" autoComplete="name" placeholder="Ada Lovelace" />
        <Field control={form.control} name="email" label="Email" type="email" autoComplete="email" placeholder="you@company.com" />
        <Field control={form.control} name="password" label="Password" type="password" autoComplete="new-password" placeholder="Create a strong password" showRules />
        {spam.fields}
        <Text type="supporting">By creating an account you agree to the <Link href="/legal/terms">Terms</Link> and <Link href="/legal/privacy">Privacy Policy</Link>.</Text>
        <Button type="submit" label="Create account" variant="primary" isLoading={form.formState.isSubmitting} width="100%" />
      </Form>
      {verifyFor ? (
        <OtpDialog isOpen email={verifyFor} onVerified={() => navigate('/dashboard')}
          onSignOut={async () => { await logout(); setVerifyFor(null) }} />
      ) : null}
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
  const spam = useAntiSpam('password_reset')
  const form = useForm<{ email: string }>({ resolver: zodResolver(emailSchema), defaultValues: { email: '' } })
  const submit = form.handleSubmit(async (values) => {
    setError(null)
    const blocked = spam.blocker()
    if (blocked) { setError(blocked); return }
    try {
      await post('/api/auth/forgot-password', { ...values, ...spam.payload })
      setSent(true)
    } catch (e) {
      setError(errorText(e))
      spam.reset()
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
          <Button type="submit" label="Send reset link" variant="primary" isLoading={form.formState.isSubmitting} width="100%" />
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
