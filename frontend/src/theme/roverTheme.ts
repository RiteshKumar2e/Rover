import { defineTheme } from '@astryxdesign/core/theme'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'

/**
 * Rover design system — "Infrastructure, made visible".
 * Drafting-paper canvas, ink typography, one ultramarine accent for active/actionable state,
 * live-green reserved for running services. See design/RESEARCH_AND_ART_DIRECTION.md.
 */
export const roverTheme = defineTheme({
  name: 'rover',
  extends: neutralTheme,
  typography: {
    scale: { base: 16, ratio: 1.2 },
    body: {
      family: 'IBM Plex Sans',
      fallbacks: '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
    },
    heading: {
      family: 'IBM Plex Sans',
      fallbacks: '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
      weight: 'medium',
      weights: { 1: 'medium', 2: 'medium', 3: 'semibold' },
    },
    code: {
      family: 'IBM Plex Mono',
      fallbacks: '"SF Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    },
  },
  radius: { base: 4, multiplier: 1 },
  motion: { fast: 150, medium: 260, slow: 420, ratio: 0.75 },
  tokens: {
    '--color-background-body': ['#F5F3EE', '#0D0F14'],
    '--color-background-surface': ['#FFFFFF', '#14171E'],
    '--color-background-card': ['#FFFFFF', '#14171E'],
    '--color-background-muted': ['#EEEBE4', '#1A1E27'],
    '--color-background-popover': ['#FFFFFF', '#191D26'],
    '--color-text-primary': ['#15161A', '#ECEDF0'],
    '--color-text-secondary': ['#585A61', '#9CA1AD'],
    '--color-border': ['#E2DED5', '#252A35'],
    '--color-border-emphasized': ['#C9C4B8', '#363D4C'],
    '--color-accent': ['#2E44D6', '#7D8CFF'],
    '--color-on-accent': ['#FFFFFF', '#0D0F14'],
    '--color-success': ['#11804B', '#3DD68C'],
    '--color-warning': ['#9A5B00', '#F0B243'],
    '--color-error': ['#B9342F', '#F27166'],
    '--focus-outline-color': ['#2E44D6', '#7D8CFF'],
    '--focus-outline-width': '2px',
    '--focus-outline-offset': '2px',
    '--border-width': '1px',
    '--radius-element': '6px',
    '--radius-container': '8px',
    '--shadow-low': '0 1px 0 light-dark(rgba(21, 22, 26, 0.04), rgba(0, 0, 0, 0.35))',
    '--shadow-med': '0 1px 0 light-dark(rgba(21, 22, 26, 0.04), rgba(0,0,0,.3)), 0 8px 24px -12px light-dark(rgba(21, 22, 26, 0.18), rgba(0, 0, 0, 0.6))',
  },
  components: {
    button: {
      base: {
        borderRadius: '6px',
        fontWeight: '500',
        letterSpacing: '-0.005em',
        ':active': { transform: 'translateY(0.5px)' },
      },
      // Ink primary, ultramarine on hover: the same rule as the marketing site's buttons.
      'variant:primary': {
        fontWeight: '500',
        backgroundColor: 'var(--color-text-primary)',
        color: 'var(--color-background-body)',
        ':hover': { backgroundColor: 'var(--color-accent)', color: 'light-dark(#FFFFFF, #0D0F14)' },
      },
      'variant:secondary': {
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: 'var(--color-border-emphasized)',
      },
    },
    card: {
      base: {
        borderRadius: '8px',
        borderWidth: '1px',
        borderStyle: 'solid',
        borderColor: 'var(--color-border)',
      },
    },
    badge: {
      base: {
        borderRadius: '4px',
        fontWeight: '500',
      },
    },
  },
})
