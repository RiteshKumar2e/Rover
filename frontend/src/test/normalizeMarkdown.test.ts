import { describe, expect, it } from 'vitest'
import { normalizeMarkdown } from '../features/assistant/assistantApi'

describe('normalizeMarkdown', () => {
  it('turns mangled headings into real ones', () => {
    expect(normalizeMarkdown('**### Root cause**')).toBe('### Root cause')
    expect(normalizeMarkdown('  ### Fix')).toBe('### Fix')
    expect(normalizeMarkdown('###Verify')).toBe('### Verify')
    expect(normalizeMarkdown('## **Commands**:')).toBe('## Commands')
    expect(normalizeMarkdown('text\n##\nmore')).toBe('text\n\nmore')
  })
  it('leaves code, hashtags and normal text alone', () => {
    const code = '```bash\n# install\n### not a heading\n```'
    expect(normalizeMarkdown(code)).toBe(code)
    expect(normalizeMarkdown('#1 issue is the port')).toBe('#1 issue is the port')
    expect(normalizeMarkdown('Use **npm ci** here.')).toBe('Use **npm ci** here.')
  })
})
