import type { FormEvent, ReactNode } from 'react'
import { VStack } from '@astryxdesign/core/VStack'

/** Native <form> (for submit semantics and Enter-to-submit) with Astryx stack layout inside. */
export function Form({ onSubmit, children, gap = 4 }: {
  onSubmit: (e?: FormEvent) => unknown
  children: ReactNode
  gap?: 2 | 3 | 4 | 5
}) {
  return (
    <form onSubmit={(e) => { e.preventDefault(); void onSubmit(e) }} noValidate>
      <VStack gap={gap}>{children}</VStack>
    </form>
  )
}
