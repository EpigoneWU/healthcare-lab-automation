import App from './App'
import { isDemo } from './demo'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import Access from './Access.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isDemo ? <App /> : <Access />}
  </StrictMode>,
)
