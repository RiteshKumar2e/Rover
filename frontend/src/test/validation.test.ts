import { describe, expect, it } from 'vitest'
import { loginSchema, registerSchema, resetSchema } from '../features/auth/schemas'
import { configErrors } from '../pages/dashboard/NewServicePage'
import { bytes, duration, quotaValue, shortSha } from '../services/format'

describe('auth form validation', () => {
  it('rejects invalid email and short or weak passwords', () => {
    expect(loginSchema.safeParse({ email: 'nope', password: 'x' }).success).toBe(false)
    expect(registerSchema.safeParse({ email: 'a@b.co', password: 'short1' }).success).toBe(false)
    expect(registerSchema.safeParse({ email: 'a@b.co', password: '1234567890' }).success).toBe(false)
    expect(registerSchema.safeParse({ email: 'a@b.co', password: 'abcdefghij' }).success).toBe(false)
    expect(registerSchema.safeParse({ email: 'a@b.co', password: 'correct-horse-9' }).success).toBe(true)
  })

  it('requires matching passwords on reset', () => {
    const r = resetSchema.safeParse({ password: 'correct-horse-9', confirm: 'different-9x' })
    expect(r.success).toBe(false)
    expect(r.error?.issues[0].path).toEqual(['confirm'])
  })
})

describe('new service configuration validation', () => {
  const base = { name: 'api', runtime: 'auto' as const, region: 'local', root_directory: '', build_command: '',
    start_command: '', publish_directory: '', dockerfile_path: 'Dockerfile', port: '10000', health_check_path: '/',
    instance_type: 'free' }

  it('accepts a valid configuration', () => {
    expect(configErrors(base, [{ key: 'A', value: '1', is_secret: true }])).toEqual({})
  })

  it('flags bad port, path traversal, multi-line commands and env keys', () => {
    const e = configErrors({ ...base, port: '70000', root_directory: '../etc', build_command: 'a\nb',
      health_check_path: 'health' }, [{ key: '1BAD', value: 'x', is_secret: false },
      { key: 'OK', value: '', is_secret: false }, { key: 'OK', value: '', is_secret: false }])
    expect(Object.keys(e).sort()).toEqual(['build_command', 'env.0', 'env.2', 'health_check_path', 'port', 'root_directory'])
  })
})

describe('formatters', () => {
  it('formats values for display', () => {
    expect(shortSha('a41c9e2deadbeef')).toBe('a41c9e2')
    expect(bytes(64 * 1024 * 1024)).toBe('64 MB')
    expect(quotaValue(-1, 'hours')).toBe('Unlimited')
    expect(quotaValue(500, 'millicores')).toBe('0.5 vCPU')
    expect(quotaValue(1024, 'MB')).toBe('1 GB')
    expect(duration('2026-01-01T00:00:00Z', '2026-01-01T00:01:05Z')).toBe('1m 5s')
  })
})
