import type { ReactNode } from 'react'
import { BreadcrumbItem, Breadcrumbs } from '@astryxdesign/core/Breadcrumbs'
import { HStack } from '@astryxdesign/core/HStack'
import { VStack } from '@astryxdesign/core/VStack'
import { Heading } from '@astryxdesign/core/Heading'
import { Text } from '@astryxdesign/core/Text'
import { RouterLink } from '../app/RouterLink'

export interface Crumb { label: string; href?: string }

/** One header pattern for every dashboard page: breadcrumb, title, short description, actions on the right. */
export function PageHeader({ title, description, actions, meta, breadcrumbs }: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  meta?: ReactNode
  breadcrumbs?: Crumb[]
}) {
  return (
    <VStack gap={2}>
      {breadcrumbs?.length ? (
        <Breadcrumbs label="Breadcrumb">
          {breadcrumbs.map((c, i) => (
            <BreadcrumbItem key={`${c.label}-${i}`} href={c.href} as={c.href ? RouterLink : undefined}
              isCurrent={i === breadcrumbs.length - 1}>
              {c.label}
            </BreadcrumbItem>
          ))}
        </Breadcrumbs>
      ) : null}
      <HStack gap={4} hAlign="between" vAlign="center" wrap="wrap">
        <VStack gap={1}>
          <Heading level={1} type="display-3" maxLines={1}>{title}</Heading>
          {description ? <Text color="secondary">{description}</Text> : null}
          {meta}
        </VStack>
        {actions ? <HStack gap={2} wrap="wrap">{actions}</HStack> : null}
      </HStack>
    </VStack>
  )
}
