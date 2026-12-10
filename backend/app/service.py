"""One-process async run queue, cancellation, and per-action approval."""

import asyncio
import logging
from contextlib import suppress
from uuid import uuid4

from .config import Settings
from .database import Store
from .orchestration import Workflow
from .rate_limits import GroqRateLimits
from .schemas import RunRequest
from .security import Scope, redact

logger = logging.getLogger(__name__)


class Busy(RuntimeError):
    pass


class Runner:
    def __init__(self, settings: Settings, store: Store):
        self.settings, self.store = settings, store
        self.slots = asyncio.Semaphore(settings.concurrency)
        self.tasks: dict[str, asyncio.Task] = {}
        self.approvals: dict[str, tuple[str, asyncio.Future]] = {}
        self.submit_lock = asyncio.Lock()
        self.rate_limits = GroqRateLimits()

    async def submit(self, request: RunRequest, scope: Scope) -> dict:
        async with self.submit_lock:
            if len(self.tasks) >= (3 if self.settings.demo_only else 12):
                raise Busy("The run queue is full")
            if self.settings.demo_only and (
                await self.store.count_recent_runs() >= self.settings.demo_daily_runs
            ):
                raise Busy("The demo has reached its 24-hour run limit")
            run_id = str(uuid4())
            config = request.model_dump()
            secrets = ()
            if request.credentials:
                secrets = (
                    request.credentials.username.get_secret_value(),
                    request.credentials.password.get_secret_value(),
                )
            config["objective"] = redact(request.objective, secrets, 1600)
            row = await self.store.create(run_id, config)
            task = asyncio.create_task(self.run(run_id, request, scope), name=f"run-{run_id}")
            self.tasks[run_id] = task
            task.add_done_callback(lambda _: self.tasks.pop(run_id, None))
            return row

    async def run(self, run_id: str, request: RunRequest, scope: Scope):
        async def emit(kind: str, detail: dict):
            await self.store.event(run_id, kind, detail)

        async def approve(detail: dict):
            if self.settings.demo_only:
                return False
            approval_id = str(uuid4())
            future = asyncio.get_running_loop().create_future()
            self.approvals[run_id] = (approval_id, future)
            try:
                await emit("approval", {**detail, "approval_id": approval_id})
                await emit("status", {"status": "awaiting_approval"})
                async with asyncio.timeout(35):
                    allowed = await future
            except TimeoutError:
                allowed = False
            finally:
                self.approvals.pop(run_id, None)
            await emit("approval_resolved", {"approval_id": approval_id, "approved": allowed})
            await emit("status", {"status": "running"})
            return allowed

        try:
            async with self.slots:
                await emit("status", {"status": "running"})
                report = await Workflow(
                    self.settings,
                    request,
                    scope,
                    run_id,
                    emit,
                    approve,
                    rate_limits=self.rate_limits,
                ).run()
        except asyncio.CancelledError:
            report = {"status": "cancelled", "reason": "Run cancelled before execution completed"}
        except Exception as exc:
            logger.error("Run %s ended with %s", run_id, type(exc).__name__)
            report = {"status": "failed", "reason": "An internal error ended the run"}
        await self.store.finish(run_id, report)

    def resolve(self, run_id: str, approval_id: str, allowed: bool) -> bool:
        current = self.approvals.get(run_id)
        if not current or current[0] != approval_id or current[1].done():
            return False
        current[1].set_result(allowed)
        return True

    async def cancel(self, run_id: str) -> bool:
        task = self.tasks.get(run_id)
        if task is None or task.done() or task.cancelling():
            return False
        task.cancel()
        return True

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
