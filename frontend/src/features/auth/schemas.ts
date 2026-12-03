import { z } from 'zod'
import { firstPasswordProblem } from './passwordPolicy'

// Same rules as the backend (see passwordPolicy.ts).
const password = z.string().superRefine((v, ctx) => {
  const problem = firstPasswordProblem(v)
  if (problem) ctx.addIssue({ code: 'custom', message: `Password needs: ${problem.toLowerCase()}` })
})

export const loginSchema = z.object({
  email: z.string().email('Enter a valid email address'),
  password: z.string().min(1, 'Enter your password'),
})

export const registerSchema = z.object({
  name: z.string().max(120).optional(),
  email: z.string().email('Enter a valid email address'),
  password,
})

export const resetSchema = z
  .object({ password, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { message: 'Passwords do not match', path: ['confirm'] })

export const emailSchema = z.object({ email: z.string().email('Enter a valid email address') })

export type LoginValues = z.infer<typeof loginSchema>
export type RegisterValues = z.infer<typeof registerSchema>
export type ResetValues = z.infer<typeof resetSchema>

export const changePasswordSchema = z
  .object({ current: z.string().min(1, 'Enter your current password'), password, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { message: 'Passwords do not match', path: ['confirm'] })
  .refine((v) => v.password !== v.current, { message: 'Choose a different password', path: ['password'] })
export type ChangePasswordValues = z.infer<typeof changePasswordSchema>
/** Accounts created with Google/GitHub have no password yet: no current password to confirm. */
export const setPasswordSchema = z
  .object({ current: z.string(), password, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { message: 'Passwords do not match', path: ['confirm'] })
