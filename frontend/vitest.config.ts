import react from '@vitejs/plugin-react'
import { defineConfig, type ViteUserConfig } from 'vitest/config'

// Vitest 3 ships its own Vite 7 types while the app uses Vite 8, so the React plugin's (Vite 8) type
// doesn't match Vitest's Plugin type. Runtime is fine; this cast only bridges the two type copies.
// Upgrading to Vitest 4+, which supports Vite 8, removes the need for it.
const plugins = [react()] as unknown as NonNullable<ViteUserConfig['plugins']>

export default defineConfig({
  plugins,
  // Tests must not depend on the developer's frontend/.env (e.g. a Turnstile key would block forms).
  envDir: './src/test/env',
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    include: ['src/**/*.test.{ts,tsx}'],
    testTimeout: 45000, // route-level tests lazy-load whole pages; a busy laptop needs the headroom
  },
})
