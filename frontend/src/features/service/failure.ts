import type { Deployment } from '../../types/api'

/** Plain-language names for where a failed deployment stopped (from the backend's `failure_stage`). */
export const FAILURE_STAGE_LABEL: Record<string, string> = {
  handoff: 'Hand-off to build worker',
  prepare: 'Preparing (clone or detection)',
  build: 'Build',
  deploy: 'Start or health check',
}

/** One-line explanation of what did and didn't happen, never a generic "something went wrong". */
export function failureHeadline(d: Deployment): string {
  switch (d.failure_stage) {
    case 'handoff':
      return 'The build did not start because Rover could not submit the deployment to its build worker.'
    case 'prepare':
      return 'The worker started the deployment, but preparing the source failed before the build.'
    case 'build':
      return 'The build ran and failed. The previous live version, if any, is still serving traffic.'
    case 'deploy':
      return 'The build succeeded, but the new container did not start or did not pass its health check. '
        + 'The previous live version, if any, is still serving traffic.'
    default:
      return 'This deployment failed.'
  }
}
