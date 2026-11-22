# Callboard web

Next.js 16 + Tailwind 4 + shadcn/ui (Base UI) + CopilotKit v2. See the root README for running the stack.

- `npm run dev`: dev server on :3000; expects the API on `API_URL` (default http://127.0.0.1:8100)
- `src/app/api/copilotkit`: the assistant (server side; needs `OLLAMA_API_KEY`)
- `src/components/assistant`: the assistant tools that run in the browser
- Next 16 differs from older versions; read `node_modules/next/dist/docs` before changing routing or config.
