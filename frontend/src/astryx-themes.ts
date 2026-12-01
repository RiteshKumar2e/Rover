import '@astryxdesign/theme-neutral/theme.css'
import '@astryxdesign/theme-neutral/fonts.css'
// Pre-built Rover theme (no runtime style injection). Source of truth: ./theme/roverTheme.ts.
// After editing it, regenerate with `npm run theme:build` (the Astryx CLI needs Node >= 22.13).
import { roverTheme } from './theme/rover'
import './theme/rover.css'

export const themes = {
  rover: roverTheme,
} as const

export type ThemeSlug = keyof typeof themes
export const defaultThemeSlug: ThemeSlug = 'rover'
