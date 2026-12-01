import { defineTheme } from '@astryxdesign/core/theme'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'

/**
 * Rover's original design system theme.
 * Warm-neutral light canvas (#FAFAF9), crisp white surfaces (#FFFFFF),
 * restrained cobalt accent (#315EFB), and accessible semantic status tokens.
 */
export const roverTheme = defineTheme({
  name: 'rover',
  extends: neutralTheme,
  typography: {
    scale: { base: 16, ratio: 1.2 },
    body: {
      family: 'Inter',
      fallbacks: '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
    },
    heading: {
      family: 'Inter',
      fallbacks: '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
      weight: 'semibold',
      weights: { 1: 'bold', 2: 'semibold', 3: 'semibold' },
    },
    code: {
      family: 'JetBrains Mono',
      fallbacks: '"SF Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    },
  },
  radius: { base: 4, multiplier: 1 },
  motion: { fast: 150, medium: 260, slow: 420, ratio: 0.75 },
  tokens: {
    '--color-background-body': ['#FAFAF9', '#0E1014'],
    '--color-background-surface': ['#FFFFFF', '#15181E'],
    '--color-background-card': ['#FFFFFF', '#15181E'],
    '--color-background-muted': ['#F3F4F4', '#1C2029'],
    '--color-background-popover': ['#FFFFFF', '#1B1F28'],
    '--color-text-primary': ['#17191C', '#F3F4F6'],
    '--color-text-secondary': ['#565E67', '#9CA3AF'],
    '--color-border': ['#E5E7E9', '#252A34'],
    '--color-border-emphasized': ['#CFD4DA', '#353C4A'],
    '--color-accent': ['#315EFB', '#5E84FF'],
    '--color-on-accent': ['#FFFFFF', '#FFFFFF'],
    '--color-success': ['#16834A', '#22C55E'],
    '--color-warning': ['#A86A12', '#F59E0B'],
    '--color-error': ['#C43D3D', '#EF4444'],
    '--focus-outline-color': ['#315EFB', '#5E84FF'],
    '--focus-outline-width': '2px',
    '--focus-outline-offset': '2px',
    '--border-width': '1px',
    '--radius-element': '8px',
    '--radius-container': '10px',
    '--shadow-low': '0 1px 2px light-dark(rgba(23, 25, 28, 0.04), rgba(0, 0, 0, 0.35))',
    '--shadow-med': '0 4px 12px light-dark(rgba(23, 25, 28, 0.06), rgba(0, 0, 0, 0.45))',
  },
  components: {
    button: {
      base: {
        borderRadius: '8px',
        fontWeight: '500',
        ':active': { transform: 'translateY(0.5px)' },
      },
      'variant:primary': {
        fontWeight: '600',
        ':hover': { backgroundColor: 'light-dark(#244BD0, #4A72F5)' },
      },
      'variant:secondary': {
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: 'var(--color-border-emphasized)',
      },
    },
    card: {
      base: {
        borderRadius: '10px',
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: 'var(--color-border)',
      },
    },
    badge: {
      base: {
        borderRadius: '6px',
        fontWeight: '500',
      },
    },
  },
})
