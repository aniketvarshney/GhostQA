# Architecture

A run combines three kinds of state. **Run configuration** defines scope, categories and budgets. **Browser state** holds DOM, session cookies and page history inside Chromium. **Agent state** holds the current observation, scenario queue, discoveries, actions, candidates and findings.

## Execution flow

```mermaid
stateDiagram-v2
    [*] --> Planner
    Planner --> Executor
    Planner --> Verifier: Initial observation has a candidate
    Planner --> Reporter: Inference failure
    Executor --> Executor: Action succeeded or recoverable failure
    Executor --> Planner: Replan or repeated failure
    Executor --> Approval: Gated interaction
    Approval --> Executor: Decision recorded
    Approval --> Verifier: Evidence collected
    Executor --> Verifier: Candidate observed
    Verifier --> Executor: Finding recorded
    Executor --> Reporter: Scenario queue or budget ends
    Reporter --> [*]
```

1. `main.create_app` validates the request. `Scope.create` checks exact origins, allowed hosts and address policy.
2. `Runner.submit` persists a queued run. An asyncio semaphore limits concurrent browser tasks. A run starts an isolated Chromium context per selected viewport.
3. `Workflow.planner` uses GPT-OSS 120B to turn the objective and a compact observation into prioritized scenarios. Before replanning it preserves incomplete goals for reporting.
4. `Workflow.executor` selects one typed action through GPT-OSS 20B. It re-observes after the action, runs deterministic checks, updates discoveries, and emits progress. Repeated action failures can select 120B and route back to the planner. Registry validation and the browser policy can decline a model proposal.
5. `Workflow.verifier` opens a fresh context, resolves replay controls by their recorded identity, replays bounded actions, and looks for the same evidence signature. GPT-OSS 120B assesses claims that need interpretation. A linked page that independently replays the same HTTP 404 or 410 can be confirmed directly. For a focused run, that result closes the blocked scenario and advances the plan. Other confirmations require a supported assessment, an independent expectation, and a matching replay. A durable defect report records the outcome separately from severity.
6. `Workflow.reporter` builds coverage and uses GPT-OSS 20B for a short summary when budget permits. Final counts are computed in Python. Cancellation and timeout unwind the browser context and can retain findings already recorded.

The deterministic baseline chooses links and ordinary buttons from observed elements. The single-model baseline uses GPT-OSS 20B for planning and actions in a direct loop. Both collect the same deterministic signals as the routed workflow. Isolated verification and regression generation are exercised by the routed workflow.

## Tool and trust boundaries

`browser/observer.py` uses fixed code to read visible text, landmarks and accessible control metadata. It never reads form input values into the observation. The model sees compact structured observations and revision-bound references. `BrowserTools.locate` reads the page again and checks the reference fingerprint before invoking a Playwright locator. Unknown inputs fail validation. Text entry uses named fixtures or memory-only sandbox credentials, and browser tools expose a fixed action set.

`browser/manager.py` intercepts HTTP requests. It checks each target's approved origin and resolves it independently. HTTPX connects to the validated numeric IP and retains the original Host header and TLS name. The browser uses a dead-end proxy for unhandled transport. Chromium service workers are disabled. The optional development Streamlit route connects only to the configured start origin and Streamlit stream path. Docker Desktop's host alias is resolved to a validated private IPv4 address and pinned for that origin. HTTP requests still pass through the request policy. Approved document redirects get a bounded refresh so the next request goes through the same validation. A browser request count, response size cap and short request timeouts bound resource use.

Every form submission and recognized consequential control requires a specific approval. A POST must match the approved form destination and consumes its authorization when forwarded. A page can still trigger side effects through a GET or JavaScript. This is a tool for trusted authorized test applications and fictional data. The private deployment exposes only the Caddy HTTPS gateway with password protection. Its browser allowlist is configured on the server and each run narrows the scope to exact origins. Shared access to arbitrary targets would require stronger process and network isolation.

Webpage content stays in the data portion of model prompts. It can still influence the model, so authorization, budgets, input validation and action approval are enforced in Python. Credentials are held in memory, enter matching same-origin POST forms, and are screened out of observations and logs by redaction. Screenshot capture is disabled when credentials are supplied.

## Model and runtime budgets

`Groq.ask` uses the provider's JSON Schema response format and validates the result with Pydantic. It requests strict output for GPT-OSS 20B and 120B. If Groq returns a JSON-generation validation error, the retry adds a short schema reminder. It tracks duration and provider-reported input and output tokens for each attempt. Bounded exponential backoff handles transient failures. Active runs in the same API process share a cooldown per Groq model and use the provider's retry and reset headers within the run deadline. A conservative byte estimate reserves budget for the next prompt and completion. HTTP 429 rejections count as attempts and have a separate retry cap. Requests that may have reached inference count against the request budget and use a conservative token estimate when usage is unavailable. The dashboard shows reported tokens and cooldowns. [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs) · [Groq rate-limit headers](https://console.groq.com/docs/rate-limits#rate-limit-headers)

The number of executed actions, replan attempts, candidate proposals, replay steps and viewport passes is capped. The optional report summary skips cooldown waits. The entire browser run has a deadline. Fixture evaluation uses the same time and exploration limits for each approach. Isolated replay has an additional explicit action allowance and shares the run deadline.

## Checkpoints and durability

LangGraph's `InMemorySaver` stores serializable intermediate snapshots while one viewport graph runs. The live `Page` and context exist outside the checkpoint. Restoring a checkpoint would restore the graph's data, with stale browser references. A process restart cannot restore cookies, redirects, page history or the side effects that already happened. GhostQA marks abandoned runs failed at startup. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

PostgreSQL stores the run, events, pages, scenarios, findings, evidence references, model attempts, and generated tests. Indexed event IDs give SSE clients a reconnect cursor. The final report, child records and completion event are committed together. Screenshot bytes stay on disk. Alembic versions the relational schema.

## Oracles and generated tests

Strong expectations can come from an advertised link loading, an uncaught exception during normal use, a visible image loading, an application fetch avoiding HTTP 5xx, or an explicit text contract. Layout heuristics and inferred visible mismatches remain tentative without an independent expectation. URL, defect category, code and evidence key form a stable signature for deduplication.

`regression.generate` renders a fixed Python template from recorded actions and a supported assertion, checks syntax with `ast.parse`, and stores source for inspection. It skips traces containing approved interactions or actions the template cannot replay. Controlled browser tests validate the generated guide test against defective and corrected fixture states.

## Module map

| Module | Responsibility |
| --- | --- |
| `orchestration.py` | State shape, graph, conditional transitions, baselines and report |
| `browser/tools.py` | Browser inputs, tool execution, guardrails and timing |
| `browser/checks.py` | Browser oracles and layout measurements |
| `llm.py` | Provider adapter, structured outputs, usage accounting |
| `main.py` and `service.py` | REST, SSE, run queue, cancellation and approval |
| `database.py` | ORM tables, transactions and event queries |
| `benchmarks/evaluator.py` | Run local scenarios and write evaluation reports |
| `frontend/src` | Dashboard, run configuration, event stream and evidence |
