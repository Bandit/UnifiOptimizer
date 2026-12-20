import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';

// Self-hosted InterVariable (docs §Licensing/§Typography) — bundled by Vite,
// no CDN. The opsz axis backs `font-optical-sizing: auto`.
import '@fontsource-variable/inter/opsz.css';

// Design tokens, Tailwind bridge, type roles. Importing the theme store applies
// the initial [data-theme] before first paint.
import './index.css';
import './theme';

import App from './App.tsx';
import { APP_BASE } from './api/base';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* Inside Home Assistant's sidebar every route sits under the Ingress path. */}
    <BrowserRouter basename={APP_BASE || undefined}>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
