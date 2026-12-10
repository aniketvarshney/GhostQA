# GhostQA benchmark

Measured 2026-12-09T09:57:00.043299+00:00 with 20 local browser scenarios.

Each trial used a mobile viewport, eight exploration actions, and 45 seconds.
Task completion uses observed action sequences for interactive cases and a page visit for inspection cases.

## Deterministic browser checks

Status **completed**. No LLM.

| Metric | Value |
| --- | --- |
| precision | 1.0 |
| recall | 0.8889 |
| f1 | 0.9412 |
| false positive rate | 0.0 |
| reproduction success | — |
| test completion | 0.8 |
| discovered page coverage | 1.0 |
| recovery rate | 1.0 |
| mean latency ms | 673.2 |
| tokens | 0 |
| model requests | 0 |

Missed defective scenarios · quantity.

| Case | Run status | Task completed | Findings | Stop reason |
| --- | --- | --- | --- | --- |
| guide | completed | yes | navigation (inconclusive) | — |
| total | completed | yes | contract (inconclusive) | — |
| preview | completed | yes | runtime (inconclusive) | — |
| catalog | completed | yes | api (inconclusive) | — |
| image | completed | yes | image (inconclusive) | — |
| board | completed | yes | overflow (suspected) | — |
| wizard | completed | yes | navigation (inconclusive) | — |
| quantity | completed | yes | — | — |
| layout | completed | yes | overlap (suspected) | — |
| help | completed | yes | — | — |
| faq | completed | yes | — | — |
| search | completed | no | — | — |
| discount | completed | yes | — | — |
| warning | completed | yes | — | — |
| form | completed | no | — | — |
| tabs | completed | yes | — | — |
| login | completed | no | — | — |
| empty | completed | yes | — | — |
| stock | completed | yes | — | — |
| filters | completed | no | — | — |

## Single GPT-OSS model

Status **partial**. Live Groq.

| Metric | Value |
| --- | --- |
| precision | 0.8889 |
| recall | 0.8889 |
| f1 | 0.8889 |
| false positive rate | 0.0 |
| reproduction success | — |
| test completion | 0.65 |
| discovered page coverage | 1.0 |
| recovery rate | 0.3913 |
| mean latency ms | 22452.0 |
| tokens | 86481 |
| model requests | 199 |

Missed defective scenarios · quantity.

| Case | Run status | Task completed | Findings | Stop reason |
| --- | --- | --- | --- | --- |
| guide | limited | no | navigation (inconclusive) | Action budget reached |
| total | limited | yes | contract (inconclusive) | Model budget exhausted |
| preview | limited | yes | runtime (inconclusive), inferred (suspected) | Model budget exhausted |
| catalog | limited | yes | api (inconclusive) | Model budget exhausted |
| image | limited | yes | image (inconclusive) | Model budget exhausted |
| board | failed | yes | overflow (suspected) | Groq request ended with HTTP 429 |
| wizard | limited | no | navigation (inconclusive) | Model budget exhausted |
| quantity | limited | yes | — | Model budget exhausted |
| layout | limited | yes | overlap (suspected) | Model budget exhausted |
| help | limited | no | — | Model budget exhausted |
| faq | failed | yes | — | Groq request ended with HTTP 429 |
| search | failed | no | — | Groq request ended with HTTP 429 |
| discount | limited | yes | — | Model budget exhausted |
| warning | limited | yes | — | Model budget exhausted |
| form | failed | no | — | Groq request ended with HTTP 429 |
| tabs | limited | yes | — | Model budget exhausted |
| login | limited | no | — | Model budget exhausted |
| empty | limited | yes | — | Model budget exhausted |
| stock | limited | yes | — | Model budget exhausted |
| filters | limited | no | — | Model budget exhausted |

## LangGraph + model routing

Status **partial**. Live Groq.

| Metric | Value |
| --- | --- |
| precision | 0.8333 |
| recall | 0.5556 |
| f1 | 0.6667 |
| false positive rate | 0.0 |
| reproduction success | 1.0 |
| test completion | 0.85 |
| discovered page coverage | 1.0 |
| recovery rate | 0.1 |
| mean latency ms | 28493.05 |
| tokens | 193548 |
| model requests | 287 |

Missed defective scenarios · catalog, image, board, quantity.

| Case | Run status | Task completed | Findings | Stop reason |
| --- | --- | --- | --- | --- |
| guide | limited | no | navigation (confirmed), inferred (rejected) | Model budget exhausted |
| total | limited | yes | contract (confirmed), inferred (rejected), inferred (suspected) | Model budget exhausted |
| preview | limited | yes | runtime (confirmed) | Model budget exhausted |
| catalog | limited | yes | api (rejected), inferred (rejected) | Model budget exhausted |
| image | limited | yes | image (rejected) | Model budget exhausted |
| board | limited | yes | overflow (rejected) | Action budget reached |
| wizard | limited | yes | navigation (confirmed), inferred (rejected) | Execution time budget exhausted |
| quantity | limited | yes | — | Action budget reached |
| layout | limited | yes | overlap (suspected), inferred (rejected), inferred (rejected) | Model budget exhausted |
| help | completed | yes | inferred (rejected) | — |
| faq | limited | yes | — | Model budget exhausted |
| search | limited | yes | — | Action budget reached |
| discount | limited | yes | — | Model budget exhausted |
| warning | limited | yes | inferred (rejected) | Model budget exhausted |
| form | limited | yes | — | Action budget reached |
| tabs | limited | yes | — | Model budget exhausted |
| login | limited | no | — | Model budget exhausted |
| empty | limited | yes | — | Model budget exhausted |
| stock | limited | yes | — | Model budget exhausted |
| filters | limited | no | — | Model budget exhausted |
