# Desktop workflow recorder

Small macOS-friendly tool: floating overlay, microphone capture, **left-click screenshots**, Whisper transcription, then a vision-language model writes `workflow.json` + `workflow.md` under `sessions/<utc-timestamp>/`.

## Setup

```bash
/opt/homebrew/bin/zsh -c 'cd /path/to/desktop-automation-agent && uv sync --group dev'
```

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`.

macOS may prompt for **Microphone**, **Screen Recording**, and **Accessibility (Input Monitoring)** for the terminal (or Python) running the app.

If audio capture fails, install PortAudio (e.g. `brew install portaudio`).

## Run

### Web control panel (record, list, run)

Terminal 1 — FastAPI (binds to `127.0.0.1` only):

```bash
/opt/homebrew/bin/zsh -c 'cd /path/to/desktop-automation-agent && uv run workflow-api'
```

Terminal 2 — Next.js UI (`pnpm`):

```bash
cd web && pnpm install && pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). Copy [`web/.env.example`](web/.env.example) to `web/.env.local` if the API runs on a non-default host or port.

**Recording caveat:** the web UI uses the same global click capture as terminal mode. While recording, avoid left-clicking inside this browser tab (use another monitor or another device for the demo); otherwise those clicks are stored as workflow steps.

Environment for the API (optional):

- `WORKFLOW_SESSIONS_ROOT` — absolute path to the `sessions` directory (defaults to `./sessions` from the process working directory).
- `WORKFLOW_API_HOST` / `WORKFLOW_API_PORT` — listen address (default `127.0.0.1:8787`).

While a workflow run is active, the UI opens **Server-Sent Events** at  
`GET /api/browser-run/log-stream?session_id={folder}&run_id={uuid}`  
(query params avoid path routing issues). Log lines come from the `browser_use`, `httpx`, `openai`, and `cdp_use` loggers. Restart `workflow-api` after pulling changes so the route is loaded.

### CLI recorder (overlay or TTY)

```bash
/opt/homebrew/bin/zsh -c 'cd /path/to/desktop-automation-agent && uv run python main.py'
# or
uv run workflow-recorder
```

If you see `No module named '_tkinter'`, use terminal mode (no overlay window):

```bash
uv run python main.py --tty
```

Start recording, narrate what you are doing, **left-click** whenever you take a meaningful step (each click stores a screenshot). Stop to run Whisper + workflow synthesis.

### Browser agent (CLI)

```bash
CHROME_PROFILE_NAME="Person 1" uv run browser-use-agent "your natural language task"
```

## Tests

```bash
uv run pytest
```
