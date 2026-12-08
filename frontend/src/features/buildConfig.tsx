import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Code } from '@astryxdesign/core/Code'
import { HStack } from '@astryxdesign/core/HStack'
import { List, ListItem } from '@astryxdesign/core/List'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import type { Detection } from '../types/api'
import { runtimeLabel, type Inspection } from './buildConfigModel'

// Detector ids -> the names people know them by.
const FRAMEWORK_LABEL: Record<string, string> = {
  next: 'Next.js', nuxt: 'Nuxt', vite: 'Vite', react: 'React', vue: 'Vue', angular: 'Angular', astro: 'Astro',
  svelte: 'Svelte', sveltekit: 'SvelteKit', remix: 'Remix', express: 'Express', nestjs: 'NestJS', nest: 'NestJS',
  fastify: 'Fastify', koa: 'Koa', hono: 'Hono', django: 'Django', flask: 'Flask', fastapi: 'FastAPI',
  streamlit: 'Streamlit', gin: 'Gin', fiber: 'Fiber', actix: 'Actix', axum: 'Axum', spring: 'Spring Boot',
}

const titleCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export function DetectionSummary({ detection, error }: { detection: Detection | null | undefined; error?: string | null }) {
  if (error) return <Banner status="warning" title={error} description="Pick another folder or runtime, or enter the commands yourself." />
  if (!detection) return null
  const framework = detection.framework ? FRAMEWORK_LABEL[detection.framework.toLowerCase()] ?? titleCase(detection.framework) : null
  const what = [runtimeLabel(detection.runtime), framework, detection.package_manager].filter(Boolean).join(' · ')
  if (!detection.supported) {
    // The detector's own note says why and what to do; the Dockerfile advice is only the fallback.
    return <Banner status="error"
      title={`${what} detected, but Rover cannot build it natively yet`}
      description={detection.notes.length ? detection.notes.join(' ') : 'Add a Dockerfile to the repository and choose the Docker runtime.'} />
  }
  return (
    <Banner status={detection.confidence === 'low' ? 'warning' : 'info'}
      title={`Detected ${what}`}
      description={(
        <VStack gap={1}>
          <Text>{titleCase(detection.confidence)} confidence, based on {detection.evidence.join(', ') || 'repository files'}.</Text>
          {detection.notes.length ? (
            <List density="compact">{detection.notes.map((n) => <ListItem key={n} label={n} />)}</List>
          ) : null}
        </VStack>
      )} />
  )
}

/** Shows whether a field uses the suggestion or the user's own value, and offers the suggestion. */
export function FieldHint({ value, suggestion, isOverride, onUseSuggestion }: {
  value: string; suggestion: string | undefined; isOverride: boolean; onUseSuggestion: () => void
}) {
  if (suggestion === undefined) return null
  if (value === suggestion) {
    return <Text type="supporting">{suggestion ? 'Suggested by Rover' : 'Rover suggests leaving this empty'}</Text>
  }
  return (
    <HStack gap={2} vAlign="center" wrap="wrap">
      <Text type="supporting">{isOverride ? 'Your value. Suggested:' : 'Suggested:'}</Text>
      {suggestion ? <Code>{suggestion}</Code> : <Text type="supporting">(empty)</Text>}
      <Button label="Use suggestion" size="sm" variant="ghost" onClick={onUseSuggestion} />
    </HStack>
  )
}

export function InspectionNotes({ insp }: { insp: Inspection }) {
  if (insp.empty) return <Banner status="warning" title="This repository is empty" description="Push some code first, then come back." />
  if (!insp.candidates.length) return <Banner status="warning" title="No application recognised" description={insp.notes[0]} />
  return (
    <VStack gap={1}>
      {insp.monorepo ? (
        <Text type="supporting">
          Monorepo{insp.workspace_tool ? ` (${insp.workspace_tool})` : ''}: {insp.candidates.length} app folders found. Commit {insp.commit_sha.slice(0, 7)}.
        </Text>
      ) : <Text type="supporting">Inspected commit {insp.commit_sha.slice(0, 7)}.</Text>}
      {insp.truncated ? <Text type="supporting">The repository is very large; only part of its file list was inspected.</Text> : null}
    </VStack>
  )
}
