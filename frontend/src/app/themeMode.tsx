import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import { Theme } from '@astryxdesign/core/theme'
import { themes, defaultThemeSlug } from '../astryx-themes'

export type ThemeMode = 'light' | 'dark' | 'system'

const KEY = 'rover.theme-mode'
const ThemeModeContext = createContext<{ mode: ThemeMode; setMode: (m: ThemeMode) => void }>({
  mode: 'light',
  setMode: () => {},
})

function initial(): ThemeMode {
  try {
    const v = localStorage.getItem(KEY)
    if (v === 'light' || v === 'dark' || v === 'system') return v
  } catch {
    /* ignore */
  }
  return 'light' // Rover defaults to the light theme
}

export function ThemeModeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ThemeMode>(initial)
  const value = useMemo(
    () => ({
      mode,
      setMode: (m: ThemeMode) => {
        setModeState(m)
        try {
          localStorage.setItem(KEY, m)
        } catch {
          /* ignore */
        }
      },
    }),
    [mode],
  )
  return (
    <ThemeModeContext.Provider value={value}>
      <Theme theme={themes[defaultThemeSlug]} mode={mode}>
        {children}
      </Theme>
    </ThemeModeContext.Provider>
  )
}

export const useThemeMode = () => useContext(ThemeModeContext)
