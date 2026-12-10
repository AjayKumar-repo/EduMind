# EduMind frontend

React 19 + TypeScript client for EduMind. It expects the backend at `http://127.0.0.1:8000` and must run on port 3000.

```powershell
npm install
npm start          # development server on http://localhost:3000
npm run build      # production build in build/
npx tsc --noEmit   # type check
```

| Folder | Contents |
|---|---|
| `src/chat/` | Chat view, sources, learning aids, learner menu |
| `src/notes/` | Notes workspace |
| `src/studio/` | Mind map and audio overview |
| `src/` | App shell, login, tests, reports and the API client (`api.ts`) |

See the [main README](../README.md) for setup of the whole app.
