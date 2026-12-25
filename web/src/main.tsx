import '@fontsource-variable/inter'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './index.css'
import { NowProvider } from './time'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <NowProvider>
      <App />
    </NowProvider>
  </StrictMode>,
)
