"""Run comparable Chromium QA trials and record measured results."""

import argparse
import asyncio
import json
import socket
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import uvicorn

from backend.app.config import Settings
from backend.app.orchestration import Workflow
from backend.app.rate_limits import GroqRateLimits
from backend.app.schemas import RunRequest
from backend.app.security import Scope
from benchmarks.demo import app
from benchmarks.metrics import score

ROOT = Path(__file__).parent
MODES = {
    "deterministic": "Deterministic browser checks",
    "single": "Single GPT-OSS model",
    "routed": "LangGraph + model routing",
}


@asynccontextmanager
async def local_demo():
    with socket.socket() as server_socket:
        server_socket.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[server_socket]))
        try:
            async with asyncio.timeout(5):
                while not server.started:  # noqa: ASYNC110
                    await asyncio.sleep(0.02)
            yield f"http://127.0.0.1:{server_socket.getsockname()[1]}"
        finally:
            server.should_exit = True
            await task


async def validate_regression(source: str, target: Path) -> str:
    await asyncio.to_thread(target.write_text, source)
    launcher = (
        "import runpy,sys; test=runpy.run_path(sys.argv[1])['test_ghostqa_regression'];\n"
        "try:\n test()\nexcept AssertionError:\n sys.exit(17)\n"
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        launcher,
        str(target),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(15):
            status = await process.wait()
    except TimeoutError:
        process.kill()
        await process.wait()
        return "timed out"
    return {0: "passed", 17: "assertion failed"}.get(status, "browser or setup error")


async def trial(
    settings: Settings,
    base: str,
    identifier: str,
    task: dict,
    mode: str,
    rate_limits: GroqRateLimits,
) -> dict:
    request = RunRequest(
        authorized=True,
        url=f"{base}/case/{identifier}",
        mode=mode,
        objective=task["objective"],
        contracts=task.get("contracts", []),
        max_steps=8,
        max_seconds=45,
        max_depth=2,
        viewports=["mobile"],
        categories=[
            "functional",
            "errors",
            "responsive",
            "exploratory",
            "authentication",
        ],
        credentials={"username": "student@example.test", "password": "workshop-test"}
        if task.get("authentication")
        else None,
    )
    events: list[tuple[str, dict]] = []

    async def emit(kind: str, detail: dict):
        events.append((kind, detail))

    async def approve(detail: dict) -> bool:
        return detail["form_submission"] and identifier in {"form", "login"}

    scope = await Scope.create(request.url, [], settings)
    run_id = str(uuid4())
    report = await Workflow(
        settings,
        request,
        scope,
        run_id,
        emit,
        approve,
        rate_limits=rate_limits,
    ).run()
    findings = []
    for finding in report["findings"]:
        regression = finding.get("regression")
        validation = None
        if regression:
            path = settings.artifacts / run_id / "regression.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            validation = {"defective": await validate_regression(regression["source"], path)}
            if identifier == "guide":
                app.state.fixed_guide = True
                try:
                    validation["fixed"] = await validate_regression(regression["source"], path)
                finally:
                    app.state.fixed_guide = False
        findings.append(
            {
                "code": finding["code"],
                "status": finding["status"],
                "replayed": any(item.get("attempted", False) for item in finding["attempts"]),
                "reproduced": any(item["result"] == "reproduced" for item in finding["attempts"]),
                **({"regression": validation} if validation else {}),
            }
        )
    coverage = report["coverage"]
    expected_actions = iter(task.get("completion_actions", []))
    expected = next(expected_actions, None)
    for kind, detail in events:
        if (
            expected is not None
            and kind == "action"
            and detail["ok"]
            and all(detail.get(key) == value for key, value in expected.items())
        ):
            expected = next(expected_actions, None)
    completed_task = bool(coverage["visited"]) and expected is None
    return {
        "id": identifier,
        "status": report["status"],
        "reason": report["reason"],
        "findings": findings,
        "duration_ms": report["duration_ms"],
        "discovered": len(coverage["discovered"]),
        "visited": len(coverage["visited"]),
        "scenarios": 1,
        "completed": int(completed_task),
        "failed_actions": coverage["failed_actions"],
        "recoveries": coverage["recoveries"],
        "model_requests": sum(kind == "model" for kind, _ in events),
        "tokens": sum(item.get("total_tokens", 0) for kind, item in events if kind == "model"),
    }


def markdown(report: dict) -> str:
    lines = [
        "# GhostQA benchmark",
        "",
        f"Measured {report['generated_at']} with {report['scenario_count']} local browser scenarios.",
        "",
        "Each trial used a mobile viewport, eight exploration actions, and 45 seconds.",
        "Task completion uses observed action sequences for interactive cases and a page visit for inspection cases.",
    ]
    for approach in report["approaches"]:
        lines += [
            "",
            f"## {approach['name']}",
            "",
            f"Status **{approach['status']}**. {approach['inference']}.",
        ]
        if approach.get("reason"):
            lines += ["", approach["reason"]]
        if approach.get("metrics"):
            lines += ["", "| Metric | Value |", "| --- | --- |"]
            for metric, value in approach["metrics"].items():
                label = metric.replace("_", " ")
                lines.append(f"| {label} | {value if value is not None else '—'} |")
            misses = approach["missed"]
            lines += [
                "",
                f"Missed defective scenarios · {', '.join(misses) if misses else 'none'}.",
                "",
                "| Case | Run status | Task completed | Findings | Stop reason |",
                "| --- | --- | --- | --- | --- |",
            ]
            for result in approach["trials"]:
                found = (
                    ", ".join(f"{item['code']} ({item['status']})" for item in result["findings"])
                    or "—"
                )
                complete = "yes" if result["completed"] else "no"
                reason = result["reason"] if result["status"] != "completed" else "—"
                lines.append(
                    f"| {result['id']} | {result['status']} | {complete} | {found} | {reason} |"
                )
    return "\n".join(lines) + "\n"


async def evaluate(output: Path):
    settings = Settings(allowed_hosts=["127.0.0.1"], dev_loopback=True)
    truth = json.loads((ROOT / "ground_truth" / "scenarios.json").read_text())
    tasks = json.loads((ROOT / "tasks.json").read_text())
    assert set(tasks) == {item["id"] for item in truth}
    report = {"scenario_count": len(tasks), "approaches": []}
    rate_limits = GroqRateLimits()
    async with local_demo() as base:
        for mode, title in MODES.items():
            entry = {
                "name": title,
                "inference": "No LLM" if mode == "deterministic" else "Live Groq",
            }
            if mode != "deterministic" and not settings.groq_api_key.get_secret_value():
                entry.update(status="skipped", reason="Groq API key was unavailable.")
            else:
                trials = []
                for identifier, task in tasks.items():
                    result = await trial(settings, base, identifier, task, mode, rate_limits)
                    trials.append(result)
                    print(f"{mode} · {identifier} · {result['status']}", flush=True)
                status = (
                    "completed"
                    if all(item["status"] == "completed" for item in trials)
                    else "partial"
                )
                entry.update(status=status, trials=trials, **score(trials, truth))
            report["approaches"].append(entry)
    report["generated_at"] = datetime.now(UTC).isoformat()
    await asyncio.to_thread(output.mkdir, parents=True, exist_ok=True)
    (output / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "evaluation.md").write_text(markdown(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    asyncio.run(evaluate(args.output))
