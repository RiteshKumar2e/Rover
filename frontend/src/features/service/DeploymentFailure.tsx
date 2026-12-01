import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import type { Deployment } from '../../types/api'
import { FAILURE_STAGE_LABEL, failureHeadline } from './failure'

/** Failure summary with the full, untruncated error and the actions that apply to this stage. */
export function DeploymentFailure({ deployment, onRetry, isRetrying, onLogs }: {
  deployment: Deployment
  onRetry?: () => void
  isRetrying?: boolean
  onLogs?: () => void
}) {
  if (deployment.status !== 'failed') return null
  const stage = deployment.failure_stage ? FAILURE_STAGE_LABEL[deployment.failure_stage] : null
  return (
    <Banner status="error"
      title={stage ? `Failed at: ${stage}` : 'Deployment failed'}
      description={
        <>
          {failureHeadline(deployment)}
          {deployment.error_message ? (
            <>
              <br />
              <code style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontFamily: 'var(--rv-mono)', fontSize: 13 }}>
                {deployment.error_message}
              </code>
            </>
          ) : null}
        </>
      }
      endContent={(onRetry || onLogs) ? (
        <>
          {onLogs ? <Button label="View logs" size="sm" variant="ghost" onClick={onLogs} /> : null}
          {onRetry ? <Button label="Redeploy" size="sm" isLoading={isRetrying} onClick={onRetry} /> : null}
        </>
      ) : undefined} />
  )
}
