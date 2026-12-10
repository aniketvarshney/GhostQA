# Development log

## December 8, 2026

| Phase | Implemented and checked |
| --- | --- |
| Browser foundation | Built the Workshop app, typed tools, real Chromium capture, page summaries, and request policy. The initial redirected navigation test failed because Playwright intercepted only the first hop. Scoped document redirects now create separately validated navigations, with a Chromium test for the behavior. |
| Agent and control flow | Added Pydantic outputs, the Groq adapter, a direct baseline loop, and the LangGraph workflow. A labeled model double drove real Chromium to an undisclosed navigation defect and the verifier reproduced it independently. |
| Evidence and regression | Added product-facing oracles, viewport checks, compact evidence and normalized signatures. A generated guide regression runs against the defective and corrected fixture. |
| Persistence | Applied the initial Alembic migration to a temporary local PostgreSQL database and checked model/schema agreement. Added durable events, reconnection cursors, cancellation, approvals, evidence download and report retrieval. |
| Dashboard | Built and type-checked the React interface. Added a real Chromium screenshot and event timeline, filters, covered-page metrics, a severity chart and an evaluation view. |
| Evaluation | Ran the 20 local scenarios using deterministic browser checks. Recorded two unavailable live inference approaches and the missed minimum-quantity defect. Ground truth stayed in the scorer. [Benchmark report](../benchmarks/results/evaluation.md) |
| Local deployment | Built the Docker images and verified a real browser run through Compose. Added CI definitions. The application uses a single async API process and stores screenshots outside the database. |

The verification design separates reproducibility from expected behavior. Treating every visible anomaly as a bug would inflate false positives on the clean fixture cases. The test suite includes an ordinary empty stock response and other controls for that reason.

Graph checkpoints are retained in memory. Persisting a checkpoint alone would leave browser cookies, history, and side effects unresolved. A distributed worker system would bring durability and scaling at the cost of more infrastructure and a harder-to-explain lifecycle.

The baseline missed the business-rule mismatch in the minimum-quantity control. A typed contract for numerical constraints could address that scenario. Live inference quality, latency under provider throttling, and cross-site HTML behavior remain open experiments.

The dashboard smoke test submitted a run, streamed events, loaded its PNG, opened its finding details, and verified the coverage chart and evaluation page in Chromium. The coverage page fit a 390-pixel viewport.

## December 9, 2026

Verified live Groq inference through Docker Compose using both configured GPT-OSS models. The first live run exposed a provider JSON-generation validation error. The adapter now requests strict schemas for the GPT-OSS models and retries schema-generation errors within the existing budget. The live guide run reproduced and confirmed the broken advertised link before reaching the model budget. The checked-in benchmark remains the earlier deterministic comparison.

Ran the complete 60-trial benchmark sweep, with 20 scenarios per approach. The deterministic, single GPT-OSS, and routed LangGraph modes completed 16, 13, and 17 observed tasks respectively. Detection F1 was 0.941, 0.889, and 0.667. Four single-model trials stopped after Groq returned rate-limit errors. Most remaining live trials ended at model, action, or time limits. The routed workflow confirmed four findings through isolated replay. [Benchmark report](../benchmarks/results/evaluation.md)

The generated guide regression initially hardcoded the destination when the model followed a discovered link through direct navigation. The regression continued failing after the demo link was fixed. GhostQA now uses the link's current destination when generating that regression, with a check on the original destination origin. The benchmark retains the original failure.

## December 10, 2026

Reworked Groq quota handling after a guided Workshop run exhausted its model budget during repeated throttling. Groq's cooldown is now shared within the worker process, and rejected HTTP 429 attempts have a separate retry cap. A reproduced broken link also advances a focused scenario so the agent can spend its remaining calls on the next workflow. A live rerun confirmed both seeded failures, completed with 11 model calls, recorded zero HTTP 429 responses, and waited for one provider cooldown.
