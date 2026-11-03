"""Database engine wiring for the SQLAlchemy audit repository.

``DATABASE_URL=sqlite+aiosqlite:///:memory:`` (the default) keeps the
process-local in-memory repository. Any other URL selects the SQLAlchemy
repository with one ``AsyncSession`` per request.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from structured_output_gateway.infrastructure.persistence.models import Base

IN_MEMORY_URLS = frozenset({"sqlite+aiosqlite:///:memory:", "memory", ""})


def uses_in_memory(database_url: str) -> bool:
    return database_url.strip() in IN_MEMORY_URLS


class Database:
    """Owns the async engine and session factory for one process."""

    def __init__(self, database_url: str) -> None:
        self.url = database_url
        self.engine: AsyncEngine = create_async_engine(database_url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def create_schema(self) -> None:
        # No migration tool ships with V1; create_all is idempotent for new tables.
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    async def dispose(self) -> None:
        await self.engine.dispose()
