import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Link } from '@astryxdesign/core/Link'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { VStack } from '@astryxdesign/core/VStack'
import { useOrgId } from '../../app/session'
import { Form } from '../../components/Form'
import { PageHeader } from '../../components/PageHeader'
import { QueryState } from '../../components/QueryState'
import { ServiceStatusLabel } from '../../components/Status'
import { ApiError, del, get, patch, post } from '../../services/api'
import type { Project, Service } from '../../types/api'
import { usePageMeta } from '../../hooks/usePageMeta'

type ProjectRow = Project & Record<string, unknown>
type ServiceRow = Service & Record<string, unknown>

function ProjectDialog({ isOpen, onClose, project }: { isOpen: boolean; onClose: () => void; project?: Project }) {
  const orgId = useOrgId()
  const qc = useQueryClient()
  const [name, setName] = useState(project?.name ?? '')
  const [description, setDescription] = useState(project?.description ?? '')
  const save = useMutation({
    mutationFn: () => project
      ? patch<Project>(`/api/projects/${project.id}`, { name, description })
      : post<Project>(`/api/orgs/${orgId}/projects`, { name, description }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['projects', orgId] })
      if (project) void qc.invalidateQueries({ queryKey: ['project', project.id] })
      onClose()
    },
  })
  return (
    <Dialog isOpen={isOpen} onOpenChange={(o) => !o && onClose()} purpose="form" width={480}>
      <DialogHeader title={project ? 'Project settings' : 'New project'} onOpenChange={(o) => !o && onClose()} />
      <VStack padding={4}>
        <Form onSubmit={() => name.trim() && save.mutate()}>
          {save.error ? <Banner status="error" title={save.error instanceof ApiError ? save.error.message : 'Could not save'} /> : null}
          <TextInput label="Name" value={name} onChange={setName} width="100%" hasAutoFocus />
          <TextArea label="Description" isOptional value={description} onChange={setDescription} width="100%" maxLength={500} />
          <HStack gap={2} hAlign="end">
            <Button label="Cancel" onClick={onClose} />
            <Button type="submit" label={project ? 'Save' : 'Create project'} variant="primary" isLoading={save.isPending}
              isDisabled={!name.trim()} />
          </HStack>
        </Form>
      </VStack>
    </Dialog>
  )
}

export function ProjectsPage() {
  usePageMeta('Projects')
  const orgId = useOrgId()
  const [open, setOpen] = useState(false)
  const projects = useQuery({ queryKey: ['projects', orgId], queryFn: () => get<Project[]>(`/api/orgs/${orgId}/projects`) })
  return (
    <VStack gap={6}>
      <PageHeader title="Projects" description="Group related services together."
        actions={<Button label="New project" variant="primary" icon={<Icon icon={Plus} />} onClick={() => setOpen(true)} />} />
      <QueryState query={projects}>
        {(rows) => rows.length === 0 ? (
          <EmptyState title="No projects yet" description="Create a project, then add services to it."
            actions={<Button label="New project" variant="primary" onClick={() => setOpen(true)} />} />
        ) : (
          <Table<ProjectRow> idKey="id" data={rows as ProjectRow[]} hasHover columns={[
            { key: 'name', header: 'Name', renderCell: (p) => (
              <VStack gap={0.5}>
                <Link href={`/dashboard/projects/${p.id}`} weight="semibold">{p.name}</Link>
                {p.description ? <Text type="supporting" maxLines={1}>{p.description}</Text> : null}
              </VStack>
            ) },
            { key: 'service_count', header: 'Services', align: 'end', renderCell: (p) => <Text hasTabularNumbers>{p.service_count}</Text> },
            { key: 'updated_at', header: 'Updated', renderCell: (p) => <Timestamp value={p.updated_at} format="relative" /> },
          ]} />
        )}
      </QueryState>
      {open ? <ProjectDialog isOpen onClose={() => setOpen(false)} /> : null}
    </VStack>
  )
}

export function ServicesTable({ services }: { services: Service[] }) {
  return (
    <Table<ServiceRow> idKey="id" data={services as ServiceRow[]} hasHover columns={[
      { key: 'name', header: 'Service', renderCell: (s) => (
        <VStack gap={0.5}>
          <Link href={`/dashboard/services/${s.id}`} weight="semibold">{s.name}</Link>
          <Text type="supporting" maxLines={1}>{s.url}</Text>
        </VStack>
      ) },
      { key: 'status', header: 'Status', renderCell: (s) => <ServiceStatusLabel status={s.status} /> },
      { key: 'runtime', header: 'Runtime', renderCell: (s) => <Text>{s.config?.runtime === 'auto' ? 'Auto' : s.config?.runtime}</Text> },
      { key: 'repo', header: 'Source', renderCell: (s) => <Text type="code" maxLines={1}>{s.repository?.repo_full_name} · {s.repository?.branch}</Text> },
      { key: 'updated_at', header: 'Updated', renderCell: (s) => <Timestamp value={s.updated_at} format="relative" /> },
    ]} />
  )
}

export function ProjectDetailPage() {
  const { projectId = '' } = useParams()
  const orgId = useOrgId()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const project = useQuery({ queryKey: ['project', projectId],
    queryFn: () => get<Project & { services: Service[] }>(`/api/projects/${projectId}`) })
  const remove = useMutation({
    mutationFn: () => del(`/api/projects/${projectId}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['projects', orgId] })
      navigate('/dashboard/projects')
    },
  })
  usePageMeta(project.data?.name ?? 'Project')
  return (
    <QueryState query={project}>
      {(p) => (
        <VStack gap={6}>
          <PageHeader title={p.name} description={p.description || undefined}
            actions={
              <>
                <Button label="Settings" onClick={() => setEditing(true)} />
                <Button label="Add service" variant="primary" icon={<Icon icon={Plus} />} href={`/dashboard/services/new?project=${p.id}`} />
              </>
            } />
          {p.services.length === 0 ? (
            <EmptyState title="No services in this project" description="Add a web service or static site from a Git repository."
              actions={<Button label="Add service" variant="primary" href={`/dashboard/services/new?project=${p.id}`} />} />
          ) : <ServicesTable services={p.services} />}
          <Card>
            <VStack gap={3}>
              <Heading level={3}>Delete project</Heading>
              <Text color="secondary">Only empty projects can be deleted. Delete its services first.</Text>
              {remove.error ? <Banner status="error" title={(remove.error as Error).message} /> : null}
              <HStack><Button label="Delete project" variant="destructive" isDisabled={p.services.length > 0}
                isLoading={remove.isPending} onClick={() => remove.mutate()} /></HStack>
            </VStack>
          </Card>
          {editing ? <ProjectDialog isOpen project={p} onClose={() => setEditing(false)} /> : null}
        </VStack>
      )}
    </QueryState>
  )
}
