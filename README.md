# GhostQA

GhostQA is a local QA workspace that uses Chromium to explore authorized websites, exercise ordinary user workflows, and collect evidence for product defects. A run can use deterministic browser checks or GPT-OSS to select actions from the current page. The dashboard shows live execution, findings, and coverage of the pages the run discovered.

![GhostQA overview with recorded testing sessions](docs/screenshots/overview.png)

The overview screenshot includes local integration runs using the explicitly mocked model. The recorded walkthrough shows a live Groq run, a confirmed browser finding, and the generated test replayed against broken and corrected fixtures. [42-second demo](docs/ghostqa-demo.mp4)

## Quick start

Install Docker with Compose. Copy the example environment file and start the workspace.

```bash
cp .env.example .env
docker compose up --build
```

Open the [dashboard](http://127.0.0.1:5173) and select **New session**. Use `http://127.0.0.1:8765` as the website URL, choose **Deterministic browser checks**, and confirm authorization. The local Workshop demo contains working workflows and seeded QA defects. The agent discovers them by navigating and observing the application. To focus a short run, use `http://127.0.0.1:8765/case/guide`.

If a published port is in use, set `GHOSTQA_API_PORT`, `GHOSTQA_FRONTEND_PORT`, or `GHOSTQA_DEMO_PORT` in `.env`. The run target inside Compose is still `http://127.0.0.1:8765`.

To try the GPT-OSS workflow, set `GHOSTQA_GROQ_API_KEY` in `.env`, reload the backend and demo with `docker compose up -d --force-recreate backend demo`, and choose **LangGraph with GPT-OSS model routing**. A Groq account and API key are required for this mode. The deterministic mode and automated tests can run without a key.

![A completed GhostQA session with a real Chromium capture and event timeline](docs/screenshots/live-run.png)

## Test CodeDefender locally

Start CodeDefender on port 8501. With GhostQA on Docker Desktop, add `host.docker.internal` to the existing `GHOSTQA_ALLOWED_HOSTS` list, keep `GHOSTQA_DEV_LOOPBACK=true`, and set `GHOSTQA_DEV_STREAMLIT_ORIGINS=["http://host.docker.internal:8501"]` in GhostQA's `.env`. Reload the backend and demo with `docker compose up -d --force-recreate backend demo`.

Start a deterministic run at `http://host.docker.internal:8501` with exploration depth 0 to capture the sign-in screen without exercising controls. The CodeDefender repository workflow requires a signed-in sandbox account.

## Deploy GhostQA

Use the [deployment guide](deploy/README.md) to run the full dashboard behind HTTPS and a private login. Choose approved target hostnames in the deployment environment. A separate Workshop-only profile is available for a shared recruiter demo.

## Architecture

```mermaid
flowchart LR
  UI[React dashboard] <-->|REST and SSE| API[FastAPI and async runner]
  API <--> DB[(PostgreSQL)]
  API --> P[Planner]
  P --> E[Explorer and executor]
  E <-->|Typed tools and observations| B[Playwright Chromium]
  E --> H[Action approval]
  H --> E
  E --> V[Verifier]
  V --> E
  E -->|Replan| P
  E --> R[Reporter]
  V --> R
  R --> API
  V --> A[PNG evidence and regression source]
```

Python 3.11, asyncio, and LangGraph handle execution. Pydantic validates model output and tool inputs. Groq provides GPT-OSS inference. PostgreSQL, SQLAlchemy, and Alembic handle durable run data. The frontend uses React, TypeScript, Vite, Tailwind CSS, and Recharts.

## Local development

Create a PostgreSQL database and role for the project, or use the Compose database alongside the full stack. For native development set `GHOSTQA_DATABASE_URL` to a PostgreSQL connection your host can reach. Run the following commands from the project directory.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m playwright install chromium
cp -n .env.example .env
alembic upgrade head
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In separate terminals start the demo and dashboard.

```bash
.venv/bin/uvicorn benchmarks.demo:app --host 127.0.0.1 --port 8765
```

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

| Setting | Purpose |
| --- | --- |
| `GHOSTQA_DATABASE_URL` | SQLAlchemy async PostgreSQL connection URL |
| `GHOSTQA_GROQ_API_KEY` | Key for live single-model and routed runs |
| `GHOSTQA_ROUTINE_MODEL`, `GHOSTQA_COMPLEX_MODEL` | Model IDs. Defaults are `openai/gpt-oss-20b` and `openai/gpt-oss-120b` |
| `GHOSTQA_ALLOWED_HOSTS` | JSON array of exact hostnames allowed by the server |
| `GHOSTQA_DEV_LOOPBACK` | Allows explicitly approved loopback targets for local development |
| `GHOSTQA_MAX_REQUESTS`, `GHOSTQA_MAX_TOKENS`, `GHOSTQA_MODEL_TIMEOUT` | Per-run inference limits and per-request timeout |
| `GHOSTQA_ARTIFACTS` | Local screenshot and evaluation directory |
| `GHOSTQA_CORS_ORIGINS` | JSON array of permitted dashboard origins |
| `GHOSTQA_CONCURRENCY` | Number of active runs in the API process |

## API

Explore the OpenAPI interface at [FastAPI /docs](http://127.0.0.1:8000/docs). Create a deterministic run and paste the returned ID into the second command to stream its events.

```bash
curl -fsS http://127.0.0.1:8000/api/runs \
  -H 'Content-Type: application/json' \
  --data '{"url":"http://127.0.0.1:8765/case/guide","authorized":true,"mode":"deterministic","max_steps":6}'

curl -N http://127.0.0.1:8000/api/runs/RUN_ID/events
```

Routes under `/api/runs/{id}` serve the report, findings, coverage, artifacts, and regression scripts. The SSE stream supports `Last-Event-ID`. A submission that needs approval pauses and emits an approval ID. The dashboard can approve that exact action once, decline it, or cancel the run. Add an optional `contracts` array with `path`, `test_id`, and `expected_text` when a known product requirement can be expressed as a visible text assertion.

## Evaluation and verification

The benchmark contains 20 local scenarios with separate tester tasks and scoring labels. Task completion checks observed interaction sequences independently of the agent’s own scenario status. It uses the same target, viewport, time limit, and exploration action budget for each approach. It reports case-level detection and operational metrics. A candidate may count toward detection before confirmation, which requires an independent expectation and matching isolated replay in the routed workflow.

- [Measured benchmark report](benchmarks/results/evaluation.md)
- [Machine-readable trial results](benchmarks/results/evaluation.json)

The recorded comparison ran all three approaches across 20 scenarios each. Each scenario had one trial per approach. The live runs encountered model and time budgets, and four single-model trials ended after Groq rate limiting. Detection metrics count nonrejected evidence and can include inconclusive findings. The routed workflow independently replayed and confirmed four findings.

| Approach | Defects detected | Detection F1 | Tasks completed |
| --- | --- | --- | --- |
| Deterministic | 8 of 9 | 0.941 | 16 of 20 |
| Single GPT-OSS | 8 of 9 | 0.889 | 13 of 20 |
| Routed LangGraph | 5 of 9 | 0.667 | 17 of 20 |

The benchmark also exposed a generated navigation test that continued opening a broken URL after the link was fixed. The original result remains in the report. GhostQA now regenerates supported direct-navigation tests from the current link destination.

```bash
python -m benchmarks.evaluator --output artifacts
ruff check backend benchmarks
ruff format --check backend benchmarks
pytest -q
```

To include the PostgreSQL API tests, set `GHOSTQA_TEST_DATABASE_URL` to a separate, migrated test database. The API tests create and retain test run records in that database. Frontend type checking and bundling run with `npm run build` in `frontend`.

## Limits

- GhostQA is a single-user application with one in-process queue. The hosted stack adds a password at the HTTPS gateway. Use only authorized sandbox or staging systems.
- Browser HTTP traffic is restricted to exact approved origins, including resources. Add required origins deliberately. Service workers are disabled, and scoped document redirects use a refresh. WebSocket routing defaults to blocked with an opt-in for trusted local Streamlit origins. Applications dependent on those features may behave differently.
- A browser context and graph checkpoints are process-local. PostgreSQL retains events and completed reports. Interrupted runs need a new browser session.
- Coverage describes discovered pages. Unlinked pages, unexercised states, application-specific rules, shadow DOM, and iframe content can require additional support. Layout heuristics and business expectations inferred from text remain tentative.
- Screenshots can contain application data even with fields masked, so use fictional data. Credential-enabled runs suppress screenshots. The browser and LLM see compact, sanitized page observations, and the LLM receives text only.

## Learn the project

- [Architecture](docs/ARCHITECTURE.md)
- [Learning guide](docs/LEARNING_GUIDE.md)
- [Interview preparation](docs/INTERVIEW_PREP.md)
- [Development log](docs/DEVELOPMENT_LOG.md)
