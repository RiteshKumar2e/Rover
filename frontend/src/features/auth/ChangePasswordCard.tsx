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
import { changePasswordSchema, type ChangePasswordValues } from './schemas'

export function ChangePasswordCard() {
  const [done, setDone] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const form = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { current: '', password: '', confirm: '' },
  })
  const submit = form.handleSubmit(async (v) => {
    setError(null)
    setDone(false)
    try {
      await post('/api/auth/change-password', { current_password: v.current, new_password: v.password })
      form.reset()
      setDone(true)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not change your password')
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
  return (
    <Card>
      <Form onSubmit={submit} gap={3}>
        <Heading level={3}>Change password</Heading>
        <Text type="supporting">Other devices are signed out when you change your password.</Text>
        {done ? <Banner status="success" title="Password changed" description="Other sessions have been signed out." /> : null}
        {error ? <Banner status="error" title={error} /> : null}
        {field('current', 'Current password', 'current-password')}
        {field('password', 'New password', 'new-password', true)}
        {field('confirm', 'Confirm new password', 'new-password')}
        <HStack><Button type="submit" label="Change password" variant="primary" isLoading={form.formState.isSubmitting} /></HStack>
      </Form>
    </Card>
  )
}
