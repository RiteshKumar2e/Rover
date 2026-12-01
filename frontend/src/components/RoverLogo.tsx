import { useId, type SVGProps } from 'react'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { Text } from '@astryxdesign/core/Text'

/**
 * Rover mark: an "R" whose stem is a rocket lifting off, with a spark at its base.
 * Vector rebuild of the brand logo so it stays crisp from the 16px favicon to the hero,
 * on light and dark backgrounds. Gradient ids are per-instance so hidden copies never break others.
 */
export function RoverGlyph(props: SVGProps<SVGSVGElement>) {
  const id = useId().replace(/:/g, '')
  return (
    <svg viewBox="20 20 890 790" aria-hidden="true" {...props}>
      <defs>
        <linearGradient id={`${id}-body`} x1="880" y1="60" x2="520" y2="790" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#36C2FF" />
          <stop offset="0.42" stopColor="#3F6BF7" />
          <stop offset="1" stopColor="#A07CFA" />
        </linearGradient>
        <linearGradient id={`${id}-rocket`} x1="470" y1="340" x2="60" y2="680" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#3D8BFB" />
          <stop offset="1" stopColor="#8A6CF8" />
        </linearGradient>
      </defs>
      {/* bowl + leg */}
      <path fill={`url(#${id}-body)`}
        d="M160 45H612C770 45 880 150 880 296C880 420 800 515 664 556L842 775H592L412 592C428 500 492 432 598 432C652 432 690 388 690 332C690 274 650 230 598 230H64Z" />
      {/* rocket stem */}
      <path fill={`url(#${id}-rocket)`}
        d="M466 344C430 448 384 556 332 662C318 616 290 572 250 536C178 586 104 628 38 662C106 586 160 500 214 462C290 404 380 368 466 344Z" />
      {/* spark */}
      <path fill="#CFE0FF"
        d="M200 604C206 646 222 664 262 670C222 676 206 694 200 738C194 694 178 676 138 670C178 664 194 646 200 604Z" />
    </svg>
  )
}

export function RoverMark() {
  return <Icon icon={RoverGlyph} size="lg" />
}

/** Mark + wordmark for the marketing site and auth pages. */
export function RoverWordmark() {
  return (
    <span className="wordmark">
      <RoverGlyph className="wordmark__glyph" />
      <span className="wordmark__text">Rover</span>
    </span>
  )
}

export function RoverLogo() {
  return (
    <HStack gap={2} vAlign="center">
      <RoverMark />
      <Text weight="bold" size="lg" style={{ fontFamily: 'var(--rv-brand)', letterSpacing: '-0.01em' }}>
        Rover
      </Text>
    </HStack>
  )
}
