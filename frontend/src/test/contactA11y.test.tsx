import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockApi, renderRoute } from './utils'

describe('contact form accessibility', () => {
  it('names every field and exposes the Topic choices as options', async () => {
    mockApi({
      'GET /api/auth/session': { body: { authenticated: false, me: null } },
      'GET /api/auth/providers': { body: { turnstile: false, oauth: { github: false, google: false } } },
    })
    const { container } = renderRoute('/contact')
    await screen.findByRole('combobox', { name: /Topic/ }, { timeout: 10000 })
    for (const field of container.querySelectorAll('input, textarea, select')) {
      expect(field.getAttribute('id') || field.getAttribute('name'), field.outerHTML.slice(0, 120)).toBeTruthy()
    }
    await userEvent.click(screen.getByRole('combobox', { name: /Topic/ }))
    const listbox = await screen.findByRole('listbox')
    const options = within(listbox).getAllByRole('option').map((o) => o.textContent)
    expect(options).toEqual(['Plans and pricing', 'Help with a deploy', 'Security report', 'Product feedback', 'Something else'])
  })
})
