"""Ticket ID uniqueness regressions against the configured database."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from clerix.storage import connection


@pytest.fixture(autouse=True)
def isolated_ticket_store(monkeypatch, tmp_path):
    if os.getenv("CLERIX_TEST_POSTGRES") != "1":
        monkeypatch.setenv("CLERIX_DB_BACKEND", "sqlite")
        monkeypatch.setenv("CLERIX_SQLITE_PATH", str(tmp_path / "tickets.sqlite3"))


def test_ticket_id_collision_retries_across_employees(monkeypatch):
    from clerix import mcp_server
    from types import SimpleNamespace

    monkeypatch.setenv("CLERIX_ACTOR", "E101")
    first = mcp_server.create_ticket("IT", "First laptop issue")
    collision = first["ticket_id"].removeprefix("CLX-")
    new_uuid = uuid4()
    candidates = iter([SimpleNamespace(hex=collision), new_uuid])
    monkeypatch.setattr(mcp_server.uuid, "uuid4", lambda: next(candidates))

    monkeypatch.setenv("CLERIX_ACTOR", "E102")
    second = mcp_server.create_ticket("HR", "Second payroll issue")
    assert second["ticket_id"] == "CLX-" + new_uuid.hex[:10].upper()
    assert second["ticket_id"] != first["ticket_id"]

    with connection() as (conn, p):
        original = conn.execute(
            f"SELECT employee_id,description FROM tickets WHERE ticket_id={p}",
            (first["ticket_id"],),
        ).fetchone()
        created = conn.execute(
            f"SELECT employee_id,description FROM tickets WHERE ticket_id={p}",
            (second["ticket_id"],),
        ).fetchone()
    assert original["employee_id"] == "E101" and original["description"] == "First laptop issue"
    assert created["employee_id"] == "E102" and created["description"] == "Second payroll issue"


def test_ticket_id_collision_exhaustion_never_overwrites(monkeypatch):
    from clerix import mcp_server
    from types import SimpleNamespace

    monkeypatch.setenv("CLERIX_ACTOR", "E101")
    first = mcp_server.create_ticket("IT", "Original laptop issue")
    collision = first["ticket_id"].removeprefix("CLX-")
    monkeypatch.setattr(mcp_server.uuid, "uuid4", lambda: SimpleNamespace(hex=collision))

    with pytest.raises(RuntimeError, match="unique ticket ID"):
        mcp_server.create_ticket("IT", "Different laptop issue")

    assert mcp_server.get_ticket(first["ticket_id"])["description"] == "Original laptop issue"


def test_concurrent_ticket_creations_are_unique(monkeypatch):
    from clerix import mcp_server

    monkeypatch.setenv("CLERIX_ACTOR", "E101")
    with ThreadPoolExecutor(max_workers=8) as pool:
        tickets = list(pool.map(
            lambda i: mcp_server.create_ticket("IT", f"Concurrent ticket {i}"),
            range(20),
        ))

    ids = [ticket["ticket_id"] for ticket in tickets]
    assert len(set(ids)) == len(ids) == 20
    for ticket_id in ids:
        assert mcp_server.get_ticket(ticket_id)["ticket_id"] == ticket_id

