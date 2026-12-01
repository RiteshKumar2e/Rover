/** Mirrors backend/app/schemas/auth.py::check_password exactly. Keep the two in sync. */
export const PASSWORD_MIN = 10
export const PASSWORD_MAX = 256

export interface PasswordRule { id: string; label: string; test: (v: string) => boolean }

export const PASSWORD_RULES: PasswordRule[] = [
  { id: 'length', label: `${PASSWORD_MIN} to ${PASSWORD_MAX} characters`,
    test: (v) => v.length >= PASSWORD_MIN && v.length <= PASSWORD_MAX },
  { id: 'mix', label: 'Letters mixed with numbers or symbols',
    test: (v) => v.length > 0 && !/^\d+$/.test(v) && !/^\p{L}+$/u.test(v) },
  { id: 'distinct', label: 'At least 5 different characters', test: (v) => new Set(v).size >= 5 },
  { id: 'spaces', label: 'No spaces at the start or end', test: (v) => v.length > 0 && v === v.trim() },
]

export function firstPasswordProblem(v: string): string | null {
  const failed = PASSWORD_RULES.find((r) => !r.test(v))
  return failed ? failed.label : null
}
