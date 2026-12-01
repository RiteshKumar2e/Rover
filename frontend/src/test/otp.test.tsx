import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ME, mockApi, renderRoute } from './utils'

const unverified = { ...ME, user: { ...ME.user, email_verified: false } }

afterEach(() => vi.unstubAllGlobals())

describe('email verification code', () => {
  it('opens the code popup after registering and verifies with the emailed code', async () => {
    let verified = false
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { turnstile: false, oauth: { github: false, google: false } } },
      'POST /api/auth/register': { status: 201, body: unverified },
      'POST /api/auth/verify-otp': (_url, init) => {
        const ok = JSON.parse(String(init?.body)).code === '123456'
        verified = ok
        return ok ? { body: ME } : { status: 400, body: { detail: "That code isn't right. Check the latest email and try again." } }
      },
      'GET /api/auth/me': () => ({ body: verified ? ME : unverified }),
    })
    const { router } = renderRoute('/register')
    await userEvent.type(await screen.findByLabelText('Name'), 'Ada')
    await userEvent.type(screen.getByLabelText('Email'), 'ada@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct-horse-9!')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('ada@example.com')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/register') // not let in before the code

    const input = within(dialog).getByLabelText('Verification code')
    await userEvent.type(input, '000000')
    expect(await within(dialog).findByText(/isn't right/)).toBeInTheDocument()
    await userEvent.type(input, '123456') // a full code submits by itself
    await waitFor(() => expect(router.state.location.pathname).toBe('/dashboard'))
    expect(calls.filter((c) => c.url.endsWith('/api/auth/verify-otp')).length).toBe(2)
  })

  it('asks for a code when an unverified account signs in', async () => {
    const calls = mockApi({
      'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { turnstile: false, oauth: { github: false, google: false } } },
      'POST /api/auth/login': { body: unverified },
      'POST /api/auth/resend-verification': { status: 202, body: { status: 'sent' } },
    })
    renderRoute('/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'ada@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct-horse-9!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('heading', { name: 'Verify your email' })).toBeInTheDocument()
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/auth/resend-verification'))).toBe(true))
  })
})
