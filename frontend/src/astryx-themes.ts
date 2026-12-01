import '@astryxdesign/theme-neutral/theme.css'
import '@astryxdesign/theme-neutral/fonts.css'
import { roverTheme } from './theme/roverTheme'

export const themes = {
  rover: roverTheme,
} as const

export type ThemeSlug = keyof typeof themes
export const defaultThemeSlug: ThemeSlug = 'rover'
