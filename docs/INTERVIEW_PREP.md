# GhostQA interview preparation

## 30-second explanation

GhostQA tests authorized websites through Chromium. The LangGraph planner and executor choose normal user actions from a compact page observation. Deterministic checks flag issues and the verifier compares a fresh replay with a product expectation. FastAPI and PostgreSQL support a dashboard with live events, screenshots and reports. The project includes 20 local benchmark scenarios and a measurable deterministic baseline.

## 2-minute explanation

The project starts with an authorized URL, an optional objective and a budget. The API validates the origin and queues the run. The browser takes a compact snapshot of controls, text and navigation. GPT-OSS 120B plans important workflows while 20B usually chooses the next browser action. Pydantic validates each action and Playwright resolves it against a fresh observation. After a click the agent reads updated browser state, checks layout and application failures, and emits progress into PostgreSQL for the SSE feed.

Verification uses a new browser context and replays safe recorded actions. An issue needs an independent reason to expect a different result before it can be confirmed. For supported findings the system generates a Playwright regression from fixed code and validates its syntax. The guide regression was tested on broken and corrected fixtures. Each of the three approaches ran 20 benchmark scenarios. Deterministic checks had the highest detection F1. The routed workflow completed the most observed tasks and confirmed four findings through replay. Budget limits and Groq rate limits affected the comparison.

## 5-minute explanation

1. **Problem.** Conventional regression scripts need known flows and selectors. GhostQA explores unfamiliar pages while keeping human control of consequential actions.
2. **Execution.** Explain the origin allowlist, per-viewport browser contexts, typed observations and stable reference checks. Follow one guide click from the model decision to the HTTP response event.
3. **Control.** Draw the LangGraph paths for normal execution, approval, verification and replanning. Explain action, replay, time and model budgets.
4. **Evidence.** Show the observed screenshot, HTTP status, expected behavior and independent replay. Explain why mobile overflow or a guessed business rule can remain suspected.
5. **Persistence.** Draw FastAPI, the in-process queue, PostgreSQL events, SSE and the artifact directory. Explain what happens after a restart.
6. **Evaluation.** Explain how cases are matched to ground truth and distinguish detection from confirmation. Mention the missed quantity case, the live run limits, and the red/green regression check.

## Questions and answers

1. **What makes this agentic?** The action depends on the current observation, objective and past results. The workflow can revise its plan as the page changes.
2. **Why use LangGraph?** It makes state transitions between planning, execution, approval, verification and reporting explicit. The direct baseline demonstrates a simpler alternative.
3. **Is it a group of services?** These are functions in one process. The graph describes their shared state and routing.
4. **How does the system use ReAct-style execution?** Each action yields a new observation that can inform the next decision. The timeline records observable actions and concise decisions.
5. **What is the planner's output?** A Pydantic-validated list of scenario titles and criteria prioritized around the operator's objective.
6. **What is a graph state field you would avoid serializing?** The Playwright Page or BrowserContext. They are live runtime resources.
7. **How do the models choose a tool?** They return a typed decision with an action name and references. The tool registry validates its specific input.
8. **Why use 20B and 120B?** Routine decisions favor the smaller model. Planning, repeated failures, replanning and verification use the larger model in routed runs.
9. **What proves routing performs better?** A repeatable comparison against deterministic and single-model baselines under the same conditions. The recorded comparison used one trial per case and included provider and budget limits. It shows how the approaches behaved under those conditions.
10. **How is a model response validated?** The Groq request includes a JSON schema. Pydantic validates the returned JSON before application code uses it.
11. **Why keep prompts small?** Repeatedly sending full HTML costs tokens and can obscure controls. The page snapshot and recent action window give the model relevant state.
12. **How is prompt injection addressed?** Web content is data in the prompt. Python separately controls destinations, tools, budgets and approvals.
13. **Can the LLM inspect a screenshot?** The configured GPT-OSS calls take text. Screenshots support human investigation and the browser performs layout measurements directly.
14. **Why Playwright?** It operates a real browser and gives the application locators, event callbacks, screenshots and private contexts.
15. **How does a reference become stale?** It belongs to one observation revision. The tool also compares the current element's fingerprint before operating on its locator.
16. **Why use a fresh context for reproduction?** Existing cookies, browser history or UI state can hide steps needed to reproduce the issue.
17. **How do you normalize a bug signature?** Combine the affected URL with defect category, code and observable evidence key. URL credentials and query components are excluded.
18. **What is a test oracle?** An independent source of expected behavior, such as an explicit text contract or a visible image loading invariant.
19. **Does repetition confirm a bug?** Confirmation also needs a justified expectation. Repeating mobile overflow alone leaves a tentative finding.
20. **How do you avoid false positives on HTTP 404?** A failed advertised page has navigation context. An application fetch that uses 404 for empty stock can be legitimate.
21. **How is a JavaScript exception different from a console warning?** The page error event means JavaScript raised an uncaught exception. Warnings often describe expected optional states.
22. **How is HTML validation tested?** Playwright exercises the ordinary submit control. The tool records invalid fields before submission and the browser enforces built-in validity constraints.
23. **What prevents arbitrary credential guesses?** The agent chooses named fictional or supplied sandbox fixtures. Credential fields must match their intended use in a same-origin POST form.
24. **What is an action approval?** A decision about one proposed control at a specific point in the run, identified by a unique approval ID with a timeout.
25. **How do you validate URLs?** Parse HTTP(S), require exact approved origins and server-approved hostnames, resolve their IPs and connect only to a validated numeric address.
26. **Why pin DNS results?** Connecting by validated IP avoids a second hostname resolution between the policy check and connection.
27. **How do you keep browser operations bounded?** Set action limits, deadlines, short tool timeouts, response size limits, replay limits and a graph recursion stop.
28. **How is cancellation implemented?** Cancel the worker task. Async context managers close the browser and the service persists terminal status.
29. **What does the checkpoint restore?** It describes graph execution state. Browser context and external side effects require separate handling.
30. **Why use PostgreSQL?** It provides durable run records, indexed event retrieval, and transactions for report and evidence persistence.
31. **Why is the screenshot a file?** The filesystem handles binary artifacts. The database stores references and structured metadata.
32. **What belongs in a final transaction?** The run status, report, detailed child records and completion event should commit together.
33. **Why use SSE?** Live telemetry flows one way. REST requests handle controls such as cancel and approve.
34. **How does a reconnect pick up events?** The client sends its last event ID. The server retrieves rows after that cursor.
35. **How does asyncio help here?** Browser and network tasks release the event loop while awaiting I/O, leaving API work and other runs able to progress.
36. **What happens on provider rate limiting?** Transient failures retry with bounded backoff. The model tracks requests and tokens and honors budget and time limits.
37. **How is a regression test generated?** A fixed template translates supported actions and one expected outcome. The code is syntax checked before being offered for download.
38. **What makes a regression validation meaningful?** It should fail because the expected assertion is violated and pass after the fixture is corrected. A selector timeout alone does not demonstrate the defect.
39. **How are precision and recall computed?** Precision divides matched findings by all reported codes. Recall divides matched findings by known defective cases.
40. **What is the false positive rate?** The fraction of clean cases that received any nonrejected finding.
41. **What does discovered-page coverage mean?** The number of visited or reached URLs divided by links and URLs found during the run. The rest of the site may be unknown.
42. **Why keep ground truth separate?** The agent receives ordinary testing tasks, while the scorer receives hidden defect labels to measure discovery and false positives.
43. **What is the biggest benchmarking caveat?** Twenty fixtures provide a controlled sample. Repeat trials and broader applications are needed to generalize.
44. **How would you run more concurrent sessions?** Add authenticated job submission, durable worker ownership, limits per target, browser isolation, and a shared artifact store before adding processes.
45. **How would you explain an inconclusive result?** Evidence or expected behavior was insufficient to confirm the claim. Include the observation and replay result so another investigator can follow up.
46. **What would you improve first?** Add typed numerical and interaction contracts and evaluate them against matched clean and broken cases, including the minimum-quantity miss.
