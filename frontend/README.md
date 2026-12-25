# JARVIS Desktop frontend

The React, TypeScript, Vite, Tailwind CSS, and Electron frontend runs separately
from the FastAPI backend. For the full architecture, setup, API integration, and
Windows packaging instructions, see the [desktop interface section in the
project README](../README.md#desktop-interface).

From this directory:

```powershell
npm ci
npm run dev
```

Start the Electron development window with:

```powershell
npm run electron:dev
```

Run frontend checks and create a Windows installer with:

```powershell
npm test
npm run build
npm run lint
npm run dist:win
```

Start FastAPI separately before using the frontend. The default backend URL is
`http://127.0.0.1:8000`; only localhost and loopback URLs are accepted.
