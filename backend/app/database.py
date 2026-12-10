"""Relational metadata and asynchronous persistence for runs and evidence."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TERMINAL = {"completed", "limited", "cancelled", "failed"}


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "test_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    config: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    report: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class RunChild:
    run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"), index=True)


class Event(RunChild, Base):
    __tablename__ = "agent_events"
    __table_args__ = (Index("ix_events_run_cursor", "run_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict] = mapped_column(JSON)


class Page(RunChild, Base):
    __tablename__ = "discovered_pages"

    run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), primary_key=True
    )
    url: Mapped[str] = mapped_column(String(500), primary_key=True)
    visited: Mapped[bool]


class Scenario(RunChild, Base):
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(16))
    viewport: Mapped[str] = mapped_column(String(12))


class Bug(RunChild, Base):
    __tablename__ = "bug_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    severity: Mapped[str] = mapped_column(String(12), index=True)
    detail: Mapped[dict] = mapped_column(JSON)


class Evidence(Base):
    __tablename__ = "bug_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bug_id: Mapped[str] = mapped_column(
        ForeignKey("bug_reports.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(24))
    detail: Mapped[dict] = mapped_column(JSON)


class Regression(Base):
    __tablename__ = "regression_tests"

    bug_id: Mapped[str] = mapped_column(
        ForeignKey("bug_reports.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(Text)
    validation: Mapped[str] = mapped_column(String(40))


class Usage(RunChild, Base):
    __tablename__ = "model_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str] = mapped_column(String(100), index=True)
    detail: Mapped[dict] = mapped_column(JSON)


def now():
    return datetime.now(UTC)


def run_data(run: Run) -> dict:
    return {
        "id": run.id,
        "status": run.status,
        "config": run.config,
        "created_at": run.created_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "report": run.report,
    }


def event_data(event: Event) -> dict:
    return {
        "id": event.id,
        "kind": event.kind,
        "timestamp": event.created_at.isoformat(),
        "detail": event.detail,
    }


class Store:
    def __init__(self, database_url: str):
        self.engine = create_async_engine(database_url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def create(self, run_id: str, config: dict) -> dict:
        async with self.sessions.begin() as session:
            row = Run(id=run_id, status="queued", config=config, created_at=now())
            session.add(row)
        return run_data(row)

    async def count_recent_runs(self) -> int:
        async with self.sessions() as session:
            query = select(func.count(Run.id)).where(Run.created_at >= now() - timedelta(days=1))
            return await session.scalar(query) or 0

    async def get(self, run_id: str) -> dict | None:
        async with self.sessions() as session:
            row = await session.get(Run, run_id)
            return run_data(row) if row else None

    async def runs(self, limit: int, offset: int = 0) -> list[dict]:
        async with self.sessions() as session:
            query = select(Run).order_by(Run.created_at.desc()).limit(limit).offset(offset)
            return [run_data(row) for row in await session.scalars(query)]

    async def event(self, run_id: str, kind: str, detail: dict):
        async with self.sessions.begin() as session:
            session.add(Event(run_id=run_id, kind=kind, created_at=now(), detail=detail))
            if kind == "model":
                session.add(Usage(run_id=run_id, model=detail["model"], detail=detail))
            if kind == "status":
                row = await session.get(Run, run_id)
                row.status = detail["status"]

    async def events(self, run_id: str, after: int, limit: int = 200) -> list[dict]:
        async with self.sessions() as session:
            query = (
                select(Event)
                .where(Event.run_id == run_id, Event.id > after)
                .order_by(Event.id)
                .limit(limit)
            )
            return [event_data(row) for row in await session.scalars(query)]

    async def finish(self, run_id: str, report: dict):
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id)
            row.status, row.finished_at, row.report = report["status"], now(), report
            coverage = report.get("coverage", {})
            visited = set(coverage.get("visited", []))
            session.add_all(
                [
                    Page(run_id=run_id, url=url, visited=url in visited)
                    for url in coverage.get("discovered", [])
                ]
            )
            session.add_all(
                [Scenario(run_id=run_id, **item) for item in coverage.get("scenarios", [])]
            )
            for finding in report.get("findings", []):
                session.add(
                    Bug(
                        id=finding["id"],
                        run_id=run_id,
                        severity=finding["severity"],
                        status=finding["status"],
                        detail=finding,
                    )
                )
                await session.flush()
                for kind, value in (
                    ("screenshot", finding.get("screenshot")),
                    ("console", finding["console"]),
                    ("network", finding["network"]),
                    ("reproduction", finding["attempts"]),
                ):
                    if value:
                        session.add(
                            Evidence(bug_id=finding["id"], kind=kind, detail={"value": value})
                        )
                if regression := finding.get("regression"):
                    session.add(Regression(bug_id=finding["id"], **regression))
            session.add(
                Event(
                    run_id=run_id,
                    kind="finished",
                    created_at=now(),
                    detail={"status": report["status"], "reason": report.get("reason", "")},
                )
            )

    async def interrupt_abandoned(self):
        async with self.sessions() as session:
            query = select(Run.id).where(Run.status.not_in(TERMINAL))
            abandoned = list(await session.scalars(query))
        for run_id in abandoned:
            await self.finish(run_id, {"status": "failed", "reason": "Worker restarted"})
