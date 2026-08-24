from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from structured_output_gateway.infrastructure.persistence.models import Base


@pytest.fixture(scope="session")
def db_url() -> str | None:
    return os.environ.get("GATEWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")


@pytest.fixture(scope="session")
def engine(db_url):  # type: ignore[no-untyped-def]
    if not db_url:
        pytest.skip("DATABASE_URL not set; postgres integration tests skipped")
    engine = create_engine(db_url, future=True)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(engine):  # type: ignore[no-untyped-def]
    if engine is None:
        pytest.skip("no engine")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session: Session = SessionLocal()
    yield session
    session.rollback()
    session.close()
