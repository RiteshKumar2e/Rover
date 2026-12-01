import type { SVGProps } from 'react'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Text } from '@astryxdesign/core/Text'

/** Rover mark glyph: crisp geometric square with a stylized "R" and subtle accent dot. */
function RoverGlyph(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" {...props}>
      <rect width="32" height="32" rx="8" fill="var(--color-text-primary, #17191C)" />
      <path
        d="M9.5 22.5V9.5h7.1a4.2 4.2 0 0 1 1.45 8.14L22.5 22.5h-3.65l-3.9-4.3h-2.15v4.3zm3.3-7.1h3.5a1.55 1.55 0 0 0 0-3.1h-3.5z"
        fill="var(--color-background-surface, #FFFFFF)"
      />
      <circle cx="24" cy="8.5" r="2.2" fill="var(--color-accent, #315EFB)" />
    </svg>
  )
}

export function RoverMark() {
  return <Icon icon={RoverGlyph} size="lg" />
}

export function RoverLogo() {
  return (
    <HStack gap={2} vAlign="center">
      <RoverMark />
      <Text weight="bold" size="lg" style={{ letterSpacing: '-0.02em' }}>
        Rover
      </Text>
    </HStack>
  )
}
