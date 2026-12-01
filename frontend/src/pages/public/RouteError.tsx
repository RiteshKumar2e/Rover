import { isRouteErrorResponse, useRouteError } from 'react-router-dom'
import { Button } from '@astryxdesign/core/Button'
import { Center } from '@astryxdesign/core/Center'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'

/** Shown instead of a blank screen when a page fails to load or render. */
export function RouteError() {
  const err = useRouteError()
  const chunk = err instanceof Error && /dynamically imported module|Loading chunk|Importing a module script failed/i.test(err.message)
  const notFound = isRouteErrorResponse(err) && err.status === 404
  return (
    <Center minHeight="100dvh" padding={4}>
      <EmptyState headingLevel={1}
        title={notFound ? 'Page not found' : chunk ? 'This page couldn’t load' : 'Something went wrong'}
        description={chunk ? 'Your connection dropped or Rover was updated. Reloading usually fixes it.'
          : notFound ? 'The page you were looking for does not exist.' : 'An unexpected error occurred while showing this page.'}
        actions={<HStack gap={2}><Button label="Reload" variant="primary" onClick={() => window.location.reload()} /><Button label="Go home" href="/" /></HStack>} />
    </Center>
  )
}
