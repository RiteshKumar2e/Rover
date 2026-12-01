/** Parse .env text into key/value pairs. Supports comments, `export KEY=...`, single/double quotes
 *  and \n escapes inside double quotes. Invalid lines are reported, never silently dropped. */
export interface ParsedEnv { vars: { key: string; value: string }[]; errors: string[] }

const KEY = /^[A-Za-z_][A-Za-z0-9_]*$/

export function parseDotenv(text: string): ParsedEnv {
  const vars: { key: string; value: string }[] = []
  const errors: string[] = []
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim()
    if (!line || line.startsWith('#')) return
    const body = line.replace(/^export\s+/, '')
    const eq = body.indexOf('=')
    if (eq < 1) {
      errors.push(`Line ${i + 1}: expected KEY=value`)
      return
    }
    const key = body.slice(0, eq).trim()
    let value = body.slice(eq + 1).trim()
    if (!KEY.test(key)) {
      errors.push(`Line ${i + 1}: "${key}" is not a valid variable name`)
      return
    }
    if (value.startsWith('"') && value.endsWith('"') && value.length >= 2) {
      value = value.slice(1, -1).replace(/\\n/g, '\n').replace(/\\"/g, '"')
    } else if (value.startsWith("'") && value.endsWith("'") && value.length >= 2) {
      value = value.slice(1, -1)
    } else {
      value = value.replace(/\s+#.*$/, '') // inline comment after an unquoted value
    }
    const existing = vars.findIndex((v) => v.key === key)
    if (existing >= 0) vars.splice(existing, 1) // last one wins, like dotenv
    vars.push({ key, value })
  })
  return { vars, errors }
}

/** Serialise rows back to .env text for the bulk editor. Secrets are included only if known. */
export function toDotenv(rows: { key: string; value: string }[]): string {
  return rows.filter((r) => r.key)
    .map((r) => `${r.key}=${/[\s#"'=]/.test(r.value) ? JSON.stringify(r.value) : r.value}`)
    .join('\n')
}

/** Heuristic for the secret toggle default: names that usually hold credentials. */
export function looksSecret(key: string): boolean {
  return /(SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE|API_KEY|ACCESS_KEY|CREDENTIAL|DATABASE_URL|DSN|AUTH)/i.test(key)
}
