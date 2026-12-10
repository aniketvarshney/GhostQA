"""GhostQA local REST API and reconnectable server-sent events."""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from sqlalchemy import func, select

from .config import WORKSHOP_DEMO_URL, Settings
from .database import TERMINAL, Bug, Run, Store, Usage
from .schemas import RunRequest, StrictModel
from .security import Scope, ScopeError
from .service import Busy, Runner


class RunRecord(StrictModel):
    id: UUID
    status: str
    config: dict
    created_at: str
    finished_at: str | None
    report: dict | None


class ApprovalRequest(StrictModel):
    approval_id: UUID
    approved: bool


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    store = Store(settings.database_url)
    runner = Runner(settings, store)

    @asynccontextmanager
    async def lifespan(_app):
        await store.interrupt_abandoned()
        try:
            yield
        finally:
            await runner.close()
            await store.engine.dispose()

    app = FastAPI(title="GhostQA API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )

    @app.middleware("http")
    async def verify_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if (
            request.method == "POST"
            and origin
            and origin
            not in {
                *settings.cors_origins,
                str(request.base_url).rstrip("/"),
            }
        ):
            return JSONResponse({"error": "Origin not authorized"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, exc):
        return JSONResponse(
            {
                "error": "Invalid request",
                "fields": [
                    {"path": ".".join(map(str, item["loc"])), "type": item["type"]}
                    for item in exc.errors()
                ],
            },
            status_code=422,
        )

    @app.exception_handler(HTTPException)
    async def http_error(_request, exc):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    async def existing(run_id: UUID):
        row = await store.get(str(run_id))
        if not row:
            raise HTTPException(404, "Run not found")
        return row

    @app.get("/health")
    async def health():
        async with store.sessions() as session:
            await session.execute(select(1))
        return {"status": "ok"}

    @app.post("/api/runs", status_code=202, response_model=RunRecord)
    async def create_run(request: RunRequest):
        if settings.demo_only:
            if request.url != WORKSHOP_DEMO_URL or request.scope or request.credentials:
                raise HTTPException(422, "This deployment tests the bundled Workshop demo")
            if request.mode != "deterministic" and not settings.demo_allow_ai:
                raise HTTPException(422, "AI mode is disabled for this demo")
            request = RunRequest(
                url=WORKSHOP_DEMO_URL,
                objective="Open the advertised setup guide and check whether it loads.",
                authorized=True,
                mode=request.mode,
                max_steps=6,
                max_seconds=45,
                max_depth=2,
            )
        if request.mode != "deterministic" and not settings.groq_api_key.get_secret_value():
            raise HTTPException(503, "Configure the Groq API key or select Deterministic")
        if request.credentials and "authentication" not in request.categories:
            raise HTTPException(422, "Select authentication testing to use sandbox credentials")
        if request.credentials and any(
            not 1 <= len(secret.get_secret_value()) <= 160
            for secret in (request.credentials.username, request.credentials.password)
        ):
            raise HTTPException(422, "Sandbox credential length is invalid")
        try:
            scope = await Scope.create(request.url, request.scope, settings)
            return await runner.submit(request, scope)
        except ScopeError as exc:
            raise HTTPException(422, str(exc)) from None
        except Busy as exc:
            raise HTTPException(429, str(exc)) from None

    @app.get("/api/runs", response_model=list[RunRecord])
    async def runs(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
        return await store.runs(limit, offset)

    @app.get("/api/runs/{run_id}", response_model=RunRecord)
    async def get_run(run_id: UUID):
        return await existing(run_id)

    @app.post("/api/runs/{run_id}/cancel", status_code=202)
    async def cancel(run_id: UUID):
        row = await existing(run_id)
        if row["status"] in TERMINAL or not await runner.cancel(str(run_id)):
            raise HTTPException(409, "Run is no longer cancellable")
        return {"status": "cancellation_requested"}

    @app.post("/api/runs/{run_id}/approval")
    async def approval(run_id: UUID, decision: ApprovalRequest):
        await existing(run_id)
        if not runner.resolve(str(run_id), str(decision.approval_id), decision.approved):
            raise HTTPException(409, "Approval is no longer pending")
        return {"status": "recorded"}

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: UUID, request: Request, after: int = Query(0, ge=0)):
        await existing(run_id)
        last_id = request.headers.get("last-event-id", "")
        cursor = (
            max(after, min(int(last_id), 2**31 - 1))
            if (last_id.isascii() and last_id.isdigit() and len(last_id) < 12)
            else after
        )

        async def stream():
            nonlocal cursor
            while not await request.is_disconnected():  # noqa: ASYNC110
                batch = await store.events(str(run_id), cursor)
                for item in batch:
                    cursor = item["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(item)}\n\n"
                    if item["kind"] == "finished":
                        return
                if not batch:
                    row = await store.get(str(run_id))
                    if row["status"] in TERMINAL:
                        return
                    yield ": keepalive\n\n"
                    await asyncio.sleep(0.7)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    async def report_for(run_id: UUID) -> dict:
        row = await existing(run_id)
        if row["report"] is None:
            raise HTTPException(409, "Run report is still pending")
        return row["report"]

    @app.get("/api/runs/{run_id}/bugs")
    async def bugs(run_id: UUID):
        await existing(run_id)
        async with store.sessions() as session:
            query = select(Bug).where(Bug.run_id == str(run_id)).order_by(Bug.id)
            return [row.detail for row in await session.scalars(query)]

    @app.get("/api/runs/{run_id}/coverage")
    async def coverage(run_id: UUID):
        return (await report_for(run_id)).get("coverage", {})

    @app.get("/api/runs/{run_id}/report")
    async def report(run_id: UUID):
        return await report_for(run_id)

    @app.get("/api/runs/{run_id}/regression-tests")
    async def regressions(run_id: UUID):
        return [
            {"bug_id": item["id"], **item["regression"]}
            for item in (await report_for(run_id)).get("findings", [])
            if "regression" in item
        ]

    @app.get("/api/runs/{run_id}/regression-tests/{bug_id}")
    async def regression(run_id: UUID, bug_id: UUID):
        for item in await regressions(run_id):
            if item["bug_id"] == str(bug_id):
                return PlainTextResponse(
                    item["source"],
                    headers={
                        "Content-Disposition": f'attachment; filename="test_ghostqa_{bug_id}.py"',
                    },
                )
        raise HTTPException(404, "Regression test not found")

    @app.get("/api/runs/{run_id}/artifacts/{image_id}.png")
    async def artifact(run_id: UUID, image_id: UUID):
        await existing(run_id)
        folder = (settings.artifacts / str(run_id)).resolve()
        image = (folder / f"{image_id}.png").resolve()
        if not image.is_relative_to(settings.artifacts.resolve()) or not image.is_file():
            raise HTTPException(404, "Artifact not found")
        return FileResponse(image, media_type="image/png", headers={"Cache-Control": "private"})

    @app.get("/api/metrics")
    async def metrics():
        async with store.sessions() as session:
            counts = dict(
                (await session.execute(select(Run.status, func.count()).group_by(Run.status))).all()
            )
            bug_counts = dict(
                (await session.execute(select(Bug.status, func.count()).group_by(Bug.status))).all()
            )
            severity = dict(
                (
                    await session.execute(
                        select(Bug.severity, func.count())
                        .where(Bug.status != "rejected")
                        .group_by(Bug.severity)
                    )
                ).all()
            )
            duration = await session.scalar(
                select(func.avg(func.extract("epoch", Run.finished_at - Run.created_at))).where(
                    Run.finished_at.is_not(None)
                )
            )
            usage: dict[str, dict] = {}
            async for row in await session.stream_scalars(select(Usage)):
                stats = usage.setdefault(row.model, {"requests": 0, "tokens": 0, "errors": 0})
                stats["requests"] += 1
                stats["tokens"] += row.detail.get("total_tokens", 0)
                stats["errors"] += bool(row.detail.get("error"))
        return {
            "runs": counts,
            "bugs": bug_counts,
            "severity": severity,
            "avg_seconds": float(duration) if duration is not None else None,
            "model_usage": usage,
        }

    @app.get("/api/evaluation")
    async def evaluate():
        path = settings.artifacts / "evaluation.json"
        if not path.is_file():
            path = Path("benchmarks/results/evaluation.json")
        if not path.is_file():
            return {"available": False}
        return {"available": True, **json.loads(path.read_text())}

    return app


app = create_app()
