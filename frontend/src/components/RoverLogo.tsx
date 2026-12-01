import type { SVGProps } from 'react'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Text } from '@astryxdesign/core/Text'

/** Rover mark glyph: a rounded square with an "R". Uses currentColor so it follows the theme. */
function RoverGlyph(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 32 32" {...props}>
      <rect width="32" height="32" rx="7" fill="currentColor" />
      <path
        d="M9 22V10h7.2a4.3 4.3 0 0 1 1.3 8.4L22 22h-3.6l-4-3.4H12.4V22zm3.4-6.3h3.6a1.6 1.6 0 0 0 0-3.2h-3.6z"
        fill="var(--color-background-surface, white)"
      />
    </svg>
  )
}

export function RoverMark() {
  return <Icon icon={RoverGlyph} size="lg" color="primary" />
}

export function RoverLogo() {
  return (
    <HStack gap={1.5} vAlign="center">
      <RoverMark />
      <Text weight="semibold" size="lg">
        Rover
      </Text>
    </HStack>
  )
}
