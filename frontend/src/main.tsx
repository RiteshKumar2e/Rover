import '@astryxdesign/core/reset.css'
import '@astryxdesign/core/astryx.css'
import './styles/rover.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { Providers } from './app/Providers'
import { createRouter } from './app/router'
import { initAnalytics } from './features/consent'

initAnalytics()
const router = createRouter()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Providers>
      <RouterProvider router={router} />
    </Providers>
  </StrictMode>,
)
