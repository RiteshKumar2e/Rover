import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Switch } from '@astryxdesign/core/Switch'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { Form } from '../../components/Form'
import { PasswordInput } from '../../components/PasswordInput'
import { QueryState } from '../../components/QueryState'
import { ApiError, del, get, put } from '../../services/api'
import type { EnvVar } from '../../types/api'

export const ENV_KEY = /^[A-Za-z_][A-Za-z0-9_]*$/

export function EnvTab({ serviceId }: { serviceId: string }) {
  const qc = useQueryClient()
  const vars = useQuery({ queryKey: ['env', serviceId], queryFn: () => get<EnvVar[]>(`/api/services/${serviceId}/env`) })
  const [key, setKey] = useState('')
  const [value, setValue] = useState('')
  const [secret, setSecret] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => put<EnvVar>(`/api/services/${serviceId}/env`, { key, value, is_secret: secret }),
    onSuccess: () => {
      setKey('')
      setValue('')
      setError(null)
      void qc.invalidateQueries({ queryKey: ['env', serviceId] })
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : 'Could not save'),
  })
  const remove = useMutation({
    mutationFn: (k: string) => del(`/api/services/${serviceId}/env/${encodeURIComponent(k)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['env', serviceId] }),
  })
  const keyError = key && !ENV_KEY.test(key) ? 'Letters, digits and underscores; cannot start with a digit' : undefined

  return (
    <VStack gap={4}>
      <Banner status="info" title="Changes apply on the next deploy"
        description="Values are encrypted at rest. Secret values cannot be viewed again after saving; enter a new value to replace one." />
      <Card>
        <Form onSubmit={() => !keyError && key && save.mutate()} gap={3}>
          <Text weight="semibold">Add or replace a variable</Text>
          {error ? <Banner status="error" title={error} /> : null}
          <HStack gap={3} wrap="wrap" vAlign="end">
            <TextInput label="Key" value={key} onChange={(v) => setKey(v.trim())} placeholder="DATABASE_URL" width={240}
              status={keyError ? { type: 'error', message: keyError } : undefined} />
            {secret ? (
              <PasswordInput label="Value" value={value} onChange={setValue} width={260} autoComplete="off" noun="value" />
            ) : (
              <TextInput label="Value" value={value} onChange={setValue} width={260} autoComplete="off" />
            )}
            <Switch label="Secret" value={secret} onChange={setSecret} />
            <Button type="submit" label="Save" variant="primary" isLoading={save.isPending} isDisabled={!key || !!keyError} />
          </HStack>
        </Form>
      </Card>
      <QueryState query={vars}>
        {(rows) => rows.length === 0 ? (
          <Text color="secondary">No environment variables yet.</Text>
        ) : (
          <Table<EnvVar & Record<string, unknown>>
            idKey="id"
            data={rows as (EnvVar & Record<string, unknown>)[]}
            density="compact"
            columns={[
              { key: 'key', header: 'Key', renderCell: (r) => <Text type="code">{r.key}</Text> },
              { key: 'value', header: 'Value', renderCell: (r) => r.is_secret
                ? <HStack gap={2} vAlign="center"><Text color="secondary">Hidden</Text><Badge label="Secret" /></HStack>
                : <Text type="code" maxLines={1}>{r.value}</Text> },
              { key: 'updated_at', header: 'Updated', renderCell: (r) => <Timestamp value={r.updated_at} format="relative" /> },
              { key: 'actions', header: '', align: 'end', renderCell: (r) => (
                <IconButton label={`Delete ${r.key}`} variant="ghost" size="sm" icon={<Icon icon={Trash2} />}
                  clickAction={async () => { await remove.mutateAsync(r.key) }} />
              ) },
            ]}
          />
        )}
      </QueryState>
    </VStack>
  )
}
