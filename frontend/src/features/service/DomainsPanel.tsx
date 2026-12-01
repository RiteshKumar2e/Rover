import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { Form } from '../../components/Form'
import { QueryState } from '../../components/QueryState'
import { ApiError, del, get, post } from '../../services/api'
import type { Domain } from '../../types/api'

const CERT: Record<Domain['certificate_status'], [string, 'success' | 'warning' | 'neutral' | 'error' | 'info']> = {
  issued: ['Certificate issued', 'success'],
  edge: ['HTTPS by Cloudflare', 'success'],
  requested: ['Certificate requested (Let’s Encrypt)', 'info'],
  pending: ['Certificate pending', 'info'],
  awaiting_verification: ['Awaiting DNS verification', 'warning'],
  not_configured: ['HTTPS not enabled on this installation', 'neutral'],
  failed: ['Certificate failed', 'error'],
}

function DomainCard({ d, serviceId }: { d: Domain; serviceId: string }) {
  const qc = useQueryClient()
  const [result, setResult] = useState<string | null>(null)
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['domains', serviceId] })
    void qc.invalidateQueries({ queryKey: ['org-domains'] })
  }
  const verify = useMutation({
    mutationFn: () => post<Domain & { check: { txt_verified: boolean; cname: string | null; cname_ok: boolean } }>(
      `/api/domains/${d.id}/verify`),
    onSuccess: (r) => {
      setResult(r.verified ? null : `TXT record not found yet${r.check.cname ? `; CNAME currently points to ${r.check.cname}` : ''}. DNS changes can take a while to propagate.`)
      refresh()
    },
  })
  const remove = useMutation({ mutationFn: () => del(`/api/domains/${d.id}`), onSuccess: refresh })
  const [certLabel, certVariant] = CERT[d.certificate_status] ?? [d.certificate_status, 'neutral']
  const scheme = d.certificate_status === 'not_configured' ? 'http' : 'https'
  return (
    <Card>
      <VStack gap={3}>
        <HStack gap={2} hAlign="between" vAlign="center" wrap="wrap">
          <HStack gap={2} vAlign="center">
            {d.verified ? <Link href={`${scheme}://${d.hostname}`} isExternalLink>{d.hostname}</Link>
              : <Text weight="semibold">{d.hostname}</Text>}
            <Badge label={d.kind === 'generated' ? 'Rover URL' : 'Custom'} />
            <Badge label={d.verified ? 'Verified' : 'Unverified'} variant={d.verified ? 'success' : 'warning'} />
            <Badge label={certLabel} variant={certVariant} />
          </HStack>
          {d.kind === 'custom' ? (
            <HStack gap={2}>
              {!d.verified ? <Button label="Verify DNS" size="sm" isLoading={verify.isPending} onClick={() => verify.mutate()} /> : null}
              <Button label="Remove" size="sm" variant="destructive" isLoading={remove.isPending} onClick={() => remove.mutate()} />
            </HStack>
          ) : null}
        </HStack>
        {d.kind === 'custom' && !d.verified && d.dns_instructions ? (
          <VStack gap={2}>
            <Text color="secondary">Add these records at your DNS provider, then verify.</Text>
            <MetadataList label={{ position: 'start', width: 160 }}>
              <MetadataListItem label="TXT name"><Text type="code">{d.dns_instructions.txt_record.name}</Text></MetadataListItem>
              <MetadataListItem label="TXT value"><Text type="code">{d.dns_instructions.txt_record.value}</Text></MetadataListItem>
              <MetadataListItem label="CNAME">
                <Text type="code">{d.dns_instructions.cname_record.value
                  ? `${d.hostname} → ${d.dns_instructions.cname_record.value}`
                  : 'Routing target not configured on this installation (CUSTOM_DOMAIN_CNAME_TARGET)'}</Text>
              </MetadataListItem>
            </MetadataList>
            {d.last_checked_at ? <Text type="supporting">Last checked <Timestamp value={d.last_checked_at} format="relative" /></Text> : null}
            {result ? <Banner status="warning" title="Not verified yet" description={result} /> : null}
          </VStack>
        ) : null}
      </VStack>
    </Card>
  )
}

export function DomainsPanel({ serviceId }: { serviceId: string }) {
  const qc = useQueryClient()
  const domains = useQuery({ queryKey: ['domains', serviceId], queryFn: () => get<Domain[]>(`/api/services/${serviceId}/domains`) })
  const [host, setHost] = useState('')
  const [error, setError] = useState<string | null>(null)
  const add = useMutation({
    mutationFn: () => post<Domain>(`/api/services/${serviceId}/domains`, { hostname: host }),
    onSuccess: () => {
      setHost('')
      setError(null)
      void qc.invalidateQueries({ queryKey: ['domains', serviceId] })
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : 'Could not add domain'),
  })
  return (
    <VStack gap={4}>
      <Card>
        <Form onSubmit={() => host && add.mutate()} gap={3}>
          <Text weight="semibold">Add a custom domain</Text>
          {error ? <Banner status="error" title={error} /> : null}
          <HStack gap={3} vAlign="end" wrap="wrap">
            <TextInput label="Domain" placeholder="app.example.com" value={host} onChange={setHost} width={260} />
            <Button type="submit" label="Add domain" variant="primary" isLoading={add.isPending} isDisabled={!host} />
          </HStack>
        </Form>
      </Card>
      <QueryState query={domains}>
        {(rows) => <VStack gap={3}>{rows.map((d) => <DomainCard key={d.id} d={d} serviceId={serviceId} />)}</VStack>}
      </QueryState>
    </VStack>
  )
}
