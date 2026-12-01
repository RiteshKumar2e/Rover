import type { ReactNode } from 'react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Skeleton } from '@astryxdesign/core/Skeleton'
import { VStack } from '@astryxdesign/core/VStack'

interface QueryLike<T> {
  data: T | undefined
  isLoading: boolean
  error: unknown
  refetch: () => unknown
}

/** Renders loading skeletons, a retryable error, or the content. */
export function QueryState<T>({ query, rows = 3, children }: {
  query: QueryLike<T>
  rows?: number
  children: (data: T) => ReactNode
}) {
  if (query.isLoading) {
    return (
      <VStack gap={2} aria-busy="true">
        {Array.from({ length: rows }, (_, i) => (
          <Skeleton key={i} index={i} height={40} />
        ))}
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
