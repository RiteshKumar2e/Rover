import { describe, expect, it } from 'vitest'
import { looksSecret, parseDotenv, toDotenv } from '../features/service/dotenv'

describe('.env parsing', () => {
  it('reads comments, export, quotes and inline comments', () => {
    const r = parseDotenv([
      '# database', 'export DATABASE_URL="postgres://db.internal:5432/app"', "GREETING='hello # not a comment'",
      'PORT_HINT=3000 # inline', 'MULTI="a\\nb"', '', 'EMPTY=',
    ].join('\n'))
    expect(r.errors).toEqual([])
    expect(Object.fromEntries(r.vars.map((v) => [v.key, v.value]))).toEqual({
      DATABASE_URL: 'postgres://db.internal:5432/app', GREETING: 'hello # not a comment', PORT_HINT: '3000', MULTI: 'a\nb', EMPTY: '',
    })
  })

  it('reports bad lines instead of dropping them silently, and the last duplicate wins', () => {
    const r = parseDotenv('1BAD=x\njust text\nA=1\nA=2')
    expect(r.errors).toEqual(['Line 1: "1BAD" is not a valid variable name', 'Line 2: expected KEY=value'])
    expect(r.vars).toEqual([{ key: 'A', value: '2' }])
  })

  it('round-trips through the bulk editor and guesses secrets by name', () => {
    const rows = [{ key: 'A', value: 'has space' }, { key: 'B', value: 'plain' }]
    expect(parseDotenv(toDotenv(rows)).vars).toEqual(rows)
    expect(looksSecret('STRIPE_SECRET_KEY')).toBe(true)
    expect(looksSecret('DATABASE_URL')).toBe(true)
    expect(looksSecret('NODE_ENV')).toBe(false)
  })
})
