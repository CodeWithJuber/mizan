import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { installStaleBuildReload } from './utils/staleBuild'
import { registerWorker } from './utils/push'
import { inviteCode } from './utils/imtihan.ts'
import { shareCode } from './features/share/logic.ts'
import '@fontsource-variable/dm-sans'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@fontsource/amiri/400.css'
import '@fontsource/amiri/700.css'
import './index.css'

installStaleBuildReload()
// Notifications-only service worker (caches nothing); harmless where unsupported.
registerWorker().catch(() => undefined)

// The public reliability page, an invited person's human-panel page and a shared
// snapshot (/s/<code>) need no sign-in and none of the app around them.
const ReliabilityPage = lazy(() => import('./pages/ReliabilityPage'))
const PanelInvitePage = lazy(() => import('./pages/PanelInvitePage'))
const SharePage = lazy(() => import('./pages/SharePage'))
const path = window.location.pathname.replace(/\/+$/, '')
const PublicPage =
  path === '/reliability'
    ? ReliabilityPage
    : inviteCode(path)
      ? PanelInvitePage
      : shareCode(path)
        ? SharePage
        : null

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {PublicPage ? (
      <Suspense fallback={null}>
        <PublicPage />
      </Suspense>
    ) : (
      <App />
    )}
  </StrictMode>
)
