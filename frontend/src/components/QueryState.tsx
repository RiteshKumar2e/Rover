import type { ReactNode } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Spinner } from '@astryxdesign/core/Spinner'
import { VStack } from '@astryxdesign/core/VStack'

interface QueryLike<T> {
  data: T | undefined
  isLoading: boolean
  error: unknown
  refetch: () => unknown
}

/** Renders a loading spinner, a retryable error, or the content. */
export function QueryState<T>({ query, rows = 3, children }: {
  query: QueryLike<T>
  rows?: number
  children: (data: T) => ReactNode
}) {
  if (query.isLoading) {
    return (
      <VStack hAlign="center" paddingBlock={rows > 1 ? 6 : 3} aria-busy="true">
        <Spinner size="xl" label="Loading…" />
      </VStack>
    )
  }
  if (query.error || query.data === undefined) {
    const message = query.error instanceof Error ? query.error.message : 'Something went wrong'
    return (
      <Banner
        status="error"
        title="Could not load this data"
        description={message}
        endContent={<Button label="Retry" size="sm" onClick={() => query.refetch()} />}
      />
    )
  }
  return <>{children(query.data)}</>
}
