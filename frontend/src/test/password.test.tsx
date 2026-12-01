import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { PasswordInput, PasswordRequirements } from '../components/PasswordInput'
import { PASSWORD_RULES, firstPasswordProblem } from '../features/auth/passwordPolicy'
import { mockApi, renderRoute } from './utils'

function Two() {
  const [a, setA] = useState('')
  const [b, setB] = useState('')
  return (
    <>
      <PasswordInput label="New password" value={a} onChange={setA} />
      <PasswordInput label="Confirm password" value={b} onChange={setB} />
    </>
  )
}

describe('PasswordInput', () => {
  it('toggles each field independently and keeps the value', async () => {
    render(<Two />)
    const first = screen.getByLabelText('New password', { selector: 'input' })
    const second = screen.getByLabelText('Confirm password', { selector: 'input' })
    await userEvent.type(first, 's3cret-value')
    expect(first).toHaveAttribute('type', 'password')
    const [toggle1, toggle2] = screen.getAllByRole('button', { name: 'Show password' })
    expect(toggle1).toHaveAttribute('type', 'button')
    await userEvent.click(toggle1)
    expect(first).toHaveAttribute('type', 'text')
    expect(first).toHaveValue('s3cret-value')
    expect(second).toHaveAttribute('type', 'password') // the other field is unaffected
    expect(screen.getByRole('button', { name: 'Hide password' })).toBeInTheDocument()
    expect(toggle2).toHaveAccessibleName('Show password')
  })

  it('is keyboard operable and does not submit the form', async () => {
    let submitted = false
    render(<form onSubmit={(e) => { e.preventDefault(); submitted = true }}><Two /></form>)
    const input = screen.getByLabelText('New password', { selector: 'input' })
    input.focus()
    await userEvent.tab()
    expect(screen.getAllByRole('button', { name: 'Show password' })[0]).toHaveFocus()
    await userEvent.keyboard('{Enter}')
    expect(input).toHaveAttribute('type', 'text')
    expect(submitted).toBe(false)
  })
})

describe('password policy', () => {
  it('matches the backend rules', () => {
    expect(firstPasswordProblem('correct-horse-9')).toBeNull()
    expect(firstPasswordProblem('short1!')).toMatch(/characters/)
    expect(firstPasswordProblem('1234567890')).toMatch(/Letters mixed/)
    expect(firstPasswordProblem('abcdefghijkl')).toMatch(/Letters mixed/)
    expect(firstPasswordProblem('aaaaaaaaa1')).toMatch(/5 different/)
    expect(firstPasswordProblem(' padded-pass-1')).toMatch(/spaces/)
  })

  it('shows live requirement state', async () => {
    function Live() {
      const [v, setV] = useState('')
      return <><PasswordInput label="Password" value={v} onChange={setV} /><PasswordRequirements value={v} /></>
    }
    render(<Live />)
    expect(screen.getAllByText('(not met)')).toHaveLength(PASSWORD_RULES.length)
    await userEvent.type(screen.getByLabelText('Password', { selector: 'input' }), 'correct-horse-9')
    expect(screen.getAllByText('(met)')).toHaveLength(PASSWORD_RULES.length)
  })
})

describe('auth pages', () => {
  it('every password field on reset has its own toggle', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } } })
    renderRoute('/reset-password?token=abcdefghijklmnop')
    expect(await screen.findAllByRole('button', { name: 'Show password' })).toHaveLength(2)
  })

  it('blocks weak passwords on sign-up with the server rule message', async () => {
    const calls = mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } } })
    renderRoute('/register')
    await userEvent.type(await screen.findByLabelText('Email'), 'a@example.com')
    await userEvent.type(screen.getByLabelText('Password', { selector: 'input' }), 'aaaaaaaaa1')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText('Password needs: at least 5 different characters')).toBeInTheDocument()
    expect(calls.some((c) => c.url.includes('/register'))).toBe(false)
  })
})

describe('social sign-in', () => {
  it('links to the provider start URL with the return path when configured', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { oauth: { github: true, google: true } } } })
    renderRoute('/login?next=%2Fdashboard%2Fusage')
    expect(await screen.findByRole('link', { name: 'Continue with GitHub' }))
      .toHaveAttribute('href', '/api/auth/oauth/github/start?next=%2Fdashboard%2Fusage')
    expect(screen.getByRole('link', { name: 'Continue with Google' })).toHaveAttribute('href', expect.stringContaining('/oauth/google/start'))
  })

  it('disables unconfigured providers and explains why', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { oauth: { github: true, google: false } } } })
    renderRoute('/register')
    expect(await screen.findByText('Google sign-in isn’t configured on this installation yet.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toHaveAttribute('aria-disabled', 'true')
  })

  it('shows a readable message after a failed OAuth return', async () => {
    mockApi({ 'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { oauth: { github: true, google: true } } } })
    renderRoute('/login?error=oauth_state')
    expect(await screen.findByText(/expired or was opened in another browser/)).toBeInTheDocument()
  })
})
