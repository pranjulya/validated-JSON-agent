import pytest


@pytest.mark.postgres
def test_alembic_upgrade_head(engine) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import inspect as sa_inspect

    inspector = sa_inspect(engine)
    tables = set(inspector.get_table_names())
    assert "generation_requests" in tables
    assert "generation_attempts" in tables
    assert "validation_failures" in tables
