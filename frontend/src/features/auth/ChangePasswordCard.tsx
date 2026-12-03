import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Text } from '@astryxdesign/core/Text'
import { Form } from '../../components/Form'
import { PasswordInput, PasswordRequirements } from '../../components/PasswordInput'
import { ApiError, post } from '../../services/api'
import { useSession } from '../../app/session'
import { changePasswordSchema, setPasswordSchema, type ChangePasswordValues } from './schemas'

/** `bare` renders just the form, for use inside a settings section that has its own title. */
export function ChangePasswordCard({ bare = false }: { bare?: boolean } = {}) {
  const [done, setDone] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { me, refresh } = useSession()
  const isSet = me?.user.has_password === false  // signed up with Google/GitHub: first password
  const form = useForm<ChangePasswordValues>({
    resolver: zodResolver(isSet ? setPasswordSchema : changePasswordSchema),
    defaultValues: { current: '', password: '', confirm: '' },
  })
  const submit = form.handleSubmit(async (v) => {
    setError(null)
    setDone(false)
    try {
      await post('/api/auth/change-password', { current_password: isSet ? '' : v.current, new_password: v.password })
      form.reset()
      setDone(true)
      if (isSet) await refresh()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : isSet ? 'Could not set your password' : 'Could not change your password')
    }
  })
  const field = (name: keyof ChangePasswordValues, label: string, auto: 'current-password' | 'new-password',
    rules = false) => (
    <Controller control={form.control} name={name} render={({ field: f, fieldState }) => (
      <>
        <PasswordInput label={label} value={f.value} onChange={f.onChange} autoComplete={auto} htmlName={name}
          status={fieldState.error ? { type: 'error', message: fieldState.error.message } : undefined} />
        {rules ? <PasswordRequirements value={f.value} /> : null}
      </>
    )} />
  )
  const body = (
    <Form onSubmit={submit} gap={3}>
      {bare ? null : <Heading level={3}>{isSet ? 'Set a password' : 'Change password'}</Heading>}
      {isSet ? (
        <Text type="supporting">You signed up with Google or GitHub. Add a password to also sign in with your email.</Text>
      ) : bare ? null : <Text type="supporting">Other devices are signed out when you change your password.</Text>}
      {done ? <Banner status="success" title={isSet ? 'Password set' : 'Password changed'}
        description={isSet ? 'You can now also sign in with your email and this password.' : 'Other sessions have been signed out.'} /> : null}
      {error ? <Banner status="error" title={error} /> : null}
      {isSet ? null : field('current', 'Current password', 'current-password')}
      {field('password', 'New password', 'new-password', true)}
      {field('confirm', 'Confirm new password', 'new-password')}
      <HStack><Button type="submit" label={isSet ? 'Set password' : 'Change password'} variant="primary" isLoading={form.formState.isSubmitting} /></HStack>
    </Form>
  )
  return bare ? body : <Card>{body}</Card>
}
