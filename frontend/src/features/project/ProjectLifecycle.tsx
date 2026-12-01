import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleDashed, Pause, Play, Trash2, XCircle } from 'lucide-react'
import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Card } from '@astryxdesign/core/Card'
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog'
import { Divider } from '@astryxdesign/core/Divider'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { List, ListItem } from '@astryxdesign/core/List'
import { Spinner } from '@astryxdesign/core/Spinner'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { Timestamp } from '@astryxdesign/core/Timestamp'
import { useToast } from '@astryxdesign/core/Toast'
import { VStack } from '@astryxdesign/core/VStack'
import { StatusLabel } from '../../components/Status'
import { ApiError, del, get, post } from '../../services/api'
import type { Project, ProjectLifecycle, ProjectLifecycleStatus, ProjectOperation, Service } from '../../types/api'

const BUSY: ProjectLifecycleStatus[] = ['suspending', 'resuming']
const RUNNING = ['live', 'failed']

const STATUS: Record<ProjectLifecycleStatus, ['success' | 'warning' | 'error' | 'accent', string]> = {
  active: ['success', 'Active'],
  suspending: ['accent', 'Suspending'],
  suspended: ['warning', 'Suspended'],
  resuming: ['accent', 'Resuming'],
  suspend_failed: ['error', 'Suspension incomplete'],
  resume_failed: ['error', 'Resume incomplete'],
}

const errorText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback)

/** Live suspend/resume state of one project. Polls only while an operation is running. */
export function useProjectLifecycle(projectId: string) {
  return useQuery({
    queryKey: ['project-lifecycle', projectId],
    queryFn: () => get<ProjectLifecycle>(`/api/projects/${projectId}/lifecycle`),
    refetchInterval: (q) => (q.state.data && BUSY.includes(q.state.data.lifecycle_status) ? 2000 : false),
  })
}

export function ProjectStatus({ status, suspendedAt }: { status: ProjectLifecycleStatus; suspendedAt?: string | null }) {
  const [variant, label] = STATUS[status]
  return (
    <HStack gap={2} vAlign="center">
      <StatusLabel variant={variant} label={label} pulsing={BUSY.includes(status)} />
      {status === 'suspended' && suspendedAt ? (
        <Text type="supporting">since <Timestamp value={suspendedAt} format="relative" /></Text>
      ) : null}
    </HStack>
  )
}

function useLifecycleAction(project: Project, kind: 'suspend' | 'resume', onDone: () => void) {
  const qc = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: () => post<ProjectLifecycle>(`/api/projects/${project.id}/${kind}`),
    onSuccess: (data) => {
      qc.setQueryData(['project-lifecycle', project.id], data)
      onDone()
      if (data.lifecycle_status === 'suspended') toast({ body: `${project.name} is suspended`, type: 'info' })
      else if (data.lifecycle_status === 'active') toast({ body: `${project.name} is active`, type: 'info' })
      else if (data.lifecycle_status === 'suspend_failed' || data.lifecycle_status === 'resume_failed')
        toast({ body: `${kind === 'suspend' ? 'Suspension' : 'Resume'} did not complete. See the details below.`, type: 'error' })
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['project', project.id] })
      void qc.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

/** Watches a running operation and refreshes the project (and tells the user) when it finishes. */
function useOperationOutcome(project: Project, state: ProjectLifecycle | undefined) {
  const qc = useQueryClient()
  const toast = useToast()
  const prev = useRef<ProjectLifecycleStatus | undefined>(undefined)
  useEffect(() => {
    const now = state?.lifecycle_status
    const was = prev.current
    prev.current = now
    if (!was || !now || was === now || !BUSY.includes(was)) return
    void qc.invalidateQueries({ queryKey: ['project', project.id] })
    void qc.invalidateQueries({ queryKey: ['projects'] })
    if (now === 'suspended') toast({ body: `${project.name} is suspended. Its containers are stopped.`, type: 'info' })
    else if (now === 'active') toast({ body: `${project.name} is active again. Services passed their health checks.`, type: 'info' })
    else toast({ body: `${was === 'suspending' ? 'Suspension' : 'Resume'} of ${project.name} did not complete`, type: 'error' })
  }, [state?.lifecycle_status, project.id, project.name, qc, toast])
}

const ACTION_TEXT = {
  suspend: { stop: 'Stop container', none: 'Nothing running; stays stopped', start: '' },
  resume: { start: 'Start container and health-check', none: 'Was stopped before; stays stopped', stop: '' },
}

function OperationPanel({ op, project, onRetry, onResume, busy }: {
  op: ProjectOperation; project: ProjectLifecycle; onRetry: () => void; onResume: () => void; busy: boolean
}) {
  const running = op.status === 'running'
  const failed = op.status === 'partial' || op.status === 'failed'
  const verb = op.kind === 'suspend' ? 'Suspending' : 'Resuming'
  return (
    <Card>
      <VStack gap={3}>
        <HStack gap={2} vAlign="center" hAlign="between" wrap="wrap">
          <Heading level={3}>{running ? `${verb} project…` : op.kind === 'suspend' ? 'Last suspension' : 'Last resume'}</Heading>
          {running ? <Spinner size="sm" label={`${verb} project`} /> : null}
        </HStack>
        {failed ? (
          <Banner status="error" title={op.error ?? 'Some services did not respond as expected'}
            description={op.kind === 'suspend'
              ? 'Services that could not be stopped are still running. Nothing was deleted. Retry, or resume the project to bring everything back.'
              : 'Services that did not pass their health check stay suspended. Fix the cause (see each service’s logs) and retry.'} />
        ) : null}
        {op.items.length === 0 ? <Text color="secondary">This project has no services.</Text> : (
          <List density="compact">
            {op.items.map((i) => (
              <ListItem key={i.service_id} label={i.service_name ?? i.service_id}
                description={i.detail ?? ACTION_TEXT[op.kind][i.action]}
                startContent={i.status === 'pending' ? <Spinner size="sm" label="Working" />
                  : <Icon icon={i.status === 'done' ? CheckCircle2 : XCircle} color={i.status === 'done' ? 'success' : 'error'} />}
                endContent={<Badge variant={i.status === 'failed' ? 'error' : i.status === 'done' ? 'success' : 'neutral'}
                  label={i.status === 'pending' ? 'Working' : i.status === 'done' ? 'Done' : 'Failed'} />} />
            ))}
          </List>
        )}
        {failed ? (
          <HStack gap={2} wrap="wrap">
            <Button label={op.kind === 'suspend' ? 'Retry suspension' : 'Retry resume'} variant="primary"
              isLoading={busy} onClick={onRetry} />
            {op.kind === 'suspend' && project.lifecycle_status === 'suspend_failed'
              ? <Button label="Resume project instead" onClick={onResume} isDisabled={busy} /> : null}
          </HStack>
        ) : null}
        {!running && !failed ? (
          <Text type="supporting">
            Finished {op.finished_at ? <Timestamp value={op.finished_at} format="relative" /> : null}
          </Text>
        ) : null}
      </VStack>
    </Card>
  )
}

/** Render-style danger zone: a reversible suspend/resume and a permanent delete, each behind a dialog. */
export function ProjectDangerZone({ project, services, onDeleted }: {
  project: Project; services: Service[]; onDeleted: () => void
}) {
  const lifecycle = useProjectLifecycle(project.id)
  const state = lifecycle.data
  const status = state?.lifecycle_status ?? project.lifecycle_status
  useOperationOutcome(project, state)
  const [dialog, setDialog] = useState<'suspend' | 'resume' | 'delete' | null>(null)
  const close = () => setDialog(null)
  const suspend = useLifecycleAction(project, 'suspend', close)
  const resume = useLifecycleAction(project, 'resume', close)
  const busy = BUSY.includes(status) || suspend.isPending || resume.isPending

  const running = services.filter((s) => RUNNING.includes(s.status))
  const stopped = services.filter((s) => !RUNNING.includes(s.status) && s.status !== 'suspended')
  const toResume = (state?.services ?? []).filter((s) => s.status === 'suspended'
    && RUNNING.includes(s.status_before_suspend ?? ''))
  const staysStopped = (state?.services ?? []).filter((s) => s.status === 'suspended'
    && !RUNNING.includes(s.status_before_suspend ?? ''))
  const suspendedLike = status === 'suspended' || status === 'resume_failed'
  const op = state?.operation

  return (
    <VStack gap={4}>
      {status === 'suspended' ? (
        <Banner status="warning" title="This project is suspended"
          description="Its services’ containers are stopped and their URLs return 404. Configuration, environment variables, deploy history and logs are kept. Deploys are paused until you resume." />
      ) : null}
      {op && (op.status === 'running' || op.status === 'partial' || op.status === 'failed') && state ? (
        <OperationPanel op={op} project={state} busy={busy}
          onRetry={() => (op.kind === 'suspend' ? suspend : resume).mutate()}
          onResume={() => setDialog('resume')} />
      ) : null}

      <Card>
        <VStack gap={4}>
          <VStack gap={1}>
            <Heading level={3}>Danger zone</Heading>
            <Text color="secondary">Actions that change what is running. Suspending can be undone; deleting cannot.</Text>
          </VStack>
          <Divider />
          <HStack gap={4} hAlign="between" vAlign="center" wrap="wrap">
            <VStack gap={1} maxWidth={560}>
              <HStack gap={2} vAlign="center">
                <Text weight="semibold">{suspendedLike ? 'Resume project' : 'Suspend project'}</Text>
                <Badge variant="warning" label="Reversible" />
              </HStack>
              <Text color="secondary">
                {suspendedLike
                  ? 'Starts the services that were running before the suspension and checks their health. Services that were already stopped stay stopped.'
                  : 'Stops every running service in this project without deleting anything. Their URLs go offline until you resume.'}
              </Text>
            </VStack>
            {suspendedLike ? (
              <Button label="Resume project" icon={<Icon icon={Play} />} variant="primary"
                isDisabled={busy} isLoading={resume.isPending} onClick={() => setDialog('resume')} />
            ) : (
              <Button label="Suspend project" icon={<Icon icon={Pause} />}
                isDisabled={busy} isLoading={suspend.isPending}
                onClick={() => setDialog('suspend')} />
            )}
          </HStack>
          <Divider />
          <HStack gap={4} hAlign="between" vAlign="center" wrap="wrap">
            <VStack gap={1} maxWidth={560}>
              <HStack gap={2} vAlign="center">
                <Text weight="semibold">Delete project</Text>
                <Badge variant="error" label="Permanent" />
              </HStack>
              <Text color="secondary">
                {services.length > 0
                  ? `Delete this project’s ${services.length} service${services.length === 1 ? '' : 's'} first. Deleting a project never deletes services for you.`
                  : 'Removes this empty project. This cannot be undone.'}
              </Text>
            </VStack>
            <Button label="Delete project" icon={<Icon icon={Trash2} />} variant="destructive"
              isDisabled={busy} onClick={() => setDialog('delete')} />
          </HStack>
        </VStack>
      </Card>

      {dialog === 'suspend' ? (
        <Dialog isOpen onOpenChange={(o) => !o && close()} purpose="form" width={480}>
          <DialogHeader title={`Suspend ${project.name}?`} onOpenChange={(o) => !o && close()} />
          <VStack gap={4} padding={4}>
            <Text>
              {running.length === 0
                ? 'No service in this project is running, so nothing will be stopped.'
                : `${running.length} running service${running.length === 1 ? '' : 's'} will be stopped:`}
            </Text>
            {running.length ? (
              <List density="compact">{running.map((s) => (
                <ListItem key={s.id} label={s.name} startContent={<Icon icon={Pause} color="secondary" />} />
              ))}</List>
            ) : null}
            {stopped.length ? (
              <Text type="supporting">
                {stopped.length} service{stopped.length === 1 ? ' is' : 's are'} not running and will stay stopped when you resume.
              </Text>
            ) : null}
            <Banner status="info" title="Nothing is deleted"
              description="Containers, images, configuration, environment variables, deploy history and logs are kept. URLs return 404 and deploys are paused while suspended." />
            {suspend.error ? <Banner status="error" title={errorText(suspend.error, 'Could not suspend the project')} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={close} />
              <Button label="Suspend project" variant="primary" icon={<Icon icon={Pause} />}
                isLoading={suspend.isPending} isDisabled={suspend.isPending} onClick={() => suspend.mutate()} />
            </HStack>
          </VStack>
        </Dialog>
      ) : null}

      {dialog === 'resume' ? (
        <Dialog isOpen onOpenChange={(o) => !o && close()} purpose="form" width={480}>
          <DialogHeader title={`Resume ${project.name}?`} onOpenChange={(o) => !o && close()} />
          <VStack gap={4} padding={4}>
            <Text>
              {toResume.length === 0
                ? 'No service was running before the suspension, so nothing will be started.'
                : `${toResume.length} service${toResume.length === 1 ? '' : 's'} will be started and health-checked:`}
            </Text>
            {toResume.length ? (
              <List density="compact">{toResume.map((s) => (
                <ListItem key={s.id} label={s.name} startContent={<Icon icon={Play} color="secondary" />} />
              ))}</List>
            ) : null}
            {staysStopped.length ? (
              <HStack gap={2} vAlign="center">
                <Icon icon={CircleDashed} color="secondary" />
                <Text type="supporting">
                  {staysStopped.map((s) => s.name).join(', ')} {staysStopped.length === 1 ? 'was' : 'were'} stopped before and will stay stopped.
                </Text>
              </HStack>
            ) : null}
            <Text type="supporting">The project shows Active only after every started service passes its health check.</Text>
            {resume.error ? <Banner status="error" title={errorText(resume.error, 'Could not resume the project')} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={close} />
              <Button label="Resume project" variant="primary" icon={<Icon icon={Play} />}
                isLoading={resume.isPending} isDisabled={resume.isPending} onClick={() => resume.mutate()} />
            </HStack>
          </VStack>
        </Dialog>
      ) : null}

      {dialog === 'delete' ? (
        <DeleteProjectDialog project={project} services={services} onClose={close} onDeleted={onDeleted} />
      ) : null}
    </VStack>
  )
}

function DeleteProjectDialog({ project, services, onClose, onDeleted }: {
  project: Project; services: Service[]; onClose: () => void; onDeleted: () => void
}) {
  const qc = useQueryClient()
  const toast = useToast()
  const [typed, setTyped] = useState('')
  const remove = useMutation({
    mutationFn: () => del(`/api/projects/${project.id}?confirm=${encodeURIComponent(typed)}`),
    onSuccess: () => {
      toast({ body: `${project.name} was deleted`, type: 'info' })
      void qc.invalidateQueries({ queryKey: ['projects'] })
      onDeleted()
    },
  })
  const blocked = services.length > 0
  return (
    <Dialog isOpen onOpenChange={(o) => !o && onClose()} purpose="form" width={480}>
      <DialogHeader title={`Delete ${project.name}?`} onOpenChange={(o) => !o && onClose()} />
      <VStack gap={4} padding={4}>
        {blocked ? (
          <>
            <Banner status="error" title="This project still has services"
              description="Delete each service from its Settings tab first. Rover never deletes services as a side effect of deleting a project." />
            <List density="compact">{services.map((s) => (
              <ListItem key={s.id} label={s.name} description={s.url} href={`/dashboard/services/${s.id}?tab=settings`} />
            ))}</List>
            <HStack hAlign="end"><Button label="Close" onClick={onClose} /></HStack>
          </>
        ) : (
          <>
            <Text>This permanently deletes the project. Type <Text type="code">{project.name}</Text> to confirm.</Text>
            <TextInput label="Project name" isLabelHidden value={typed} onChange={setTyped} width="100%"
              placeholder={project.name} hasAutoFocus />
            {remove.error ? <Banner status="error" title={errorText(remove.error, 'Could not delete the project')} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" onClick={onClose} />
              <Button label="Delete project" variant="destructive" isDisabled={typed !== project.name || remove.isPending}
                isLoading={remove.isPending} onClick={() => remove.mutate()} />
            </HStack>
          </>
        )}
      </VStack>
    </Dialog>
  )
}
