# Learning guide

Start with the local guide scenario and keep the browser test, graph and event timeline open as you read. Watch the observed URL change, then map the browser event to the candidate and final finding.

| Technology | Why GhostQA uses it | Where to study | Alternative and exercise |
| --- | --- | --- | --- |
| Python asyncio | Network calls and browser waits let other runs and API requests make progress | `Workflow.run`, `Runner.run` | A sync worker works for one task. Add a logging timestamp and start two runs to see their lifetimes overlap. |
| Playwright | Chromium exposes real navigation, locators, screenshots and response events | `browser/manager.py` and `BrowserTools.run` | Selenium shares the browser automation goal. Inspect the DOM and change a button label to trigger stale-reference handling. |
| Pydantic | External payloads become typed values before action code receives them | `schemas.py` and the tool registry | Dataclasses work for trusted internal values. Give a tool an invalid key or fixture and inspect the result. |
| LangGraph | Named transitions make a bounded observe-act loop traceable | `Workflow.run_graph` and `Workflow.routes` | A direct loop works for the baseline. Draw the path after a failed action and after a candidate. |
| Groq and GPT-OSS | Hosted inference selects browser actions and interprets evidence | `Groq.ask`, `Workflow.context` | A compatible local model could implement the same `ask` interface. Compare model request events with and without repeated failures. |
| FastAPI and SSE | The API accepts work while a separate browser task emits progress | `create_app`, `events`, `Runner.submit` | WebSockets support two-way streams. Reconnect with a saved event ID and confirm the replay starts after it. |
| PostgreSQL and SQLAlchemy | Run history and evidence records survive process exit | `Store.finish` and `backend/migrations` | SQLite suits a small embedded prototype. Inspect the completion transaction and explain what a partial commit would show. |
| Alembic | Changes to tables are versioned and repeatable | Initial migration and `backend/migrations/env.py` | Manual SQL migrations can work. Add an index in a local branch and review the generated migration before applying it. |
| React and TypeScript | UI state and API response shapes stay explicit | `frontend/src/api.ts` and `LiveRun` | Server-rendered templates are simpler for static history. Add one more known event to the timeline switch. |
| Vite, Tailwind and Recharts | Vite builds and proxies the UI. Tailwind utilities and CSS style the workspace. Recharts renders severity counts. | `vite.config.ts`, `style.css`, `Analytics` | CSS modules and SVG charts are reasonable alternatives. Check narrow layouts and compare chart totals with the API. |
| Pytest and Ruff | Tests cover real behavior and Ruff keeps source style consistent | `backend/tests` and `pyproject.toml` | unittest and another linter would also work. Make a mock return an unknown reference and assert that the next observation refreshes. |
| Docker and Actions | Local services use a reproducible setup and CI can rerun checks | `docker-compose.yml`, `Dockerfile`, `.github/workflows/ci.yml` | Native services are easier to debug on one machine. Explain why Compose starts PostgreSQL before the API migration. |

## Study sequence

1. **Browser and scope.** Work through `test_real_browser_tools`. Set a second local origin on a different port and trace which navigation policy applies.
2. **Agent and verification.** Work through `test_langgraph_replay`. Change the mock action so it misses the guide and explain why the defect disappears from the report. Then inspect the generated regression test's source.
3. **Persistence and UI.** Compare `test_persisted_report_evidence_and_resumable_stream` with the event timeline. Trace one screenshot from Chromium to a disk file and the associated API URL.
4. **Evaluation.** Pick a missed case in the benchmark, predict a narrow oracle, and add a separate test that exercises a valid control. Rerun the benchmark and compare both recall and the false positive rate.
