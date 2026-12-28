"""Actual Model Context Protocol tool server; stdio transport."""
import os
import re
import uuid
from typing import Literal

from mcp.server.fastmcp import FastMCP
from clerix.config import EMPLOYEES, EMPLOYEE_NAMES
from clerix.guardrails import redact, INJECTION, normalize, EMPLOYEE_ID
from clerix.storage import connection
from clerix.departments import read_department_directory
from clerix.ticket_store import read_employee_tickets
from clerix.monday import create_item, monday_configured

mcp = FastMCP("Clerix employee tools", log_level="ERROR")

def actor():
    value = os.environ.get("CLERIX_ACTOR","")
    if value not in EMPLOYEES:
        raise ValueError("Invalid demo identity")
    return value

@mcp.tool()
def get_employee_record(employee_id: str, field: Literal["annual_leave","sick_leave","department","asset_status"]) -> dict:
    """Get a single allowlisted field for the current employee, never arbitrary SQL or PII."""
    if employee_id != actor():
        raise ValueError("Access denied")
    with connection() as (conn,p):
        fields = {"annual_leave":"annual_leave_total, annual_leave_used","sick_leave":"sick_leave_total, sick_leave_used","department":"department","asset_status":"asset_status"}
        row = conn.execute(f"SELECT {fields[field]} FROM employees WHERE employee_id = {p}",(employee_id,)).fetchone()
        if not row:
            return {"error":"Employee not found"}
        row = dict(row)
        if field in ("annual_leave","sick_leave"):
            return {"remaining":row[field+"_total"]-row[field+"_used"],"total":row[field+"_total"],"used":row[field+"_used"]}
        return row

@mcp.tool()
def list_demo_employees() -> dict:
    """List only the public fictional demo employee names and IDs, never private records."""
    actor()
    with connection() as (conn, _):
        rows = conn.execute("SELECT employee_id FROM employees ORDER BY employee_id").fetchall()
    return {"employees": [{"employee_id": row["employee_id"], "name": EMPLOYEE_NAMES[row["employee_id"]]} for row in rows if row["employee_id"] in EMPLOYEE_NAMES]}


@mcp.tool()
def list_departments() -> dict:
    """List distinct organization departments and the requesting employee's own department.
    No employee names, private fields, vacancy claims, or write capability.
    """
    return read_department_directory(actor())


@mcp.tool()
def create_ticket(category: Literal["HR","IT"], description: str) -> dict:
    """Persist a mock helpdesk ticket for the current employee; no external service."""
    description = normalize(description)
    if not description or len(description)>1000 or INJECTION.search(description):
        raise ValueError("Invalid ticket description")
    employee = actor()
    safe_description = redact(description)
    # Let the database enforce uniqueness atomically, including when separate
    # MCP processes attempt to insert the same ID at the same time.
    with connection() as (conn,p):
        for _ in range(32):
            ticket_id = "CLX-"+uuid.uuid4().hex[:10].upper()
            inserted = conn.execute(
                f"INSERT INTO tickets(ticket_id,employee_id,category,description) VALUES ({p},{p},{p},{p}) "
                "ON CONFLICT (ticket_id) DO NOTHING RETURNING ticket_id",
                (ticket_id,employee,category,safe_description),
            ).fetchone()
            if inserted is not None:
                break
        else:
            raise RuntimeError("Could not allocate a unique ticket ID")
    return {"ticket_id":ticket_id,"category":category,"status":"Open"}

@mcp.tool()
def list_tickets() -> dict:
    """Read the current employee's own tickets and counts; no board-wide access or writes."""
    return read_employee_tickets(actor())

@mcp.tool()
def get_ticket(ticket_id: str) -> dict:
    """Read a saved ticket owned by the current demo employee."""
    employee = actor()
    if not re.fullmatch(r"CLX-[A-F0-9]{10}", ticket_id):
        return {"error": "Ticket not found"}
    with connection() as (conn, p):
        row = conn.execute(f"SELECT ticket_id, category, description, status, created_at FROM tickets WHERE ticket_id={p} AND employee_id={p}", (ticket_id, employee)).fetchone()
        if not row:
            return {"error": "Ticket not found"}
        ticket = dict(row)
        ticket["description"] = redact(ticket["description"])
        ticket["created_at"] = str(ticket["created_at"])
        if p == "%s":
            table = conn.execute("SELECT to_regclass('monday_ticket_links') AS relation").fetchone()
            exists = bool(table["relation"])
        else:
            exists = bool(conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='monday_ticket_links'").fetchone())
        if exists:
            link = conn.execute(f"SELECT item_id FROM monday_ticket_links WHERE ticket_id={p}", (ticket_id,)).fetchone()
            if link:
                ticket["monday_item_id"] = link["item_id"]
        return ticket

@mcp.tool()
def create_monday_ticket(ticket_id: str) -> dict:
    """Mirror an existing local ticket belonging to the current employee onto monday.com."""
    employee = actor()
    if not monday_configured():
        return {"status": "not_configured"}
    with connection() as (conn, p):
        row = conn.execute(f"SELECT category, description FROM tickets WHERE ticket_id={p} AND employee_id={p}", (ticket_id, employee)).fetchone()
        if not row:
            raise ValueError("Ticket unavailable or access denied")
        conn.execute("CREATE TABLE IF NOT EXISTS monday_ticket_links (ticket_id VARCHAR(20) PRIMARY KEY REFERENCES tickets(ticket_id), item_id TEXT NOT NULL)")
        previous = conn.execute(f"SELECT item_id FROM monday_ticket_links WHERE ticket_id={p}", (ticket_id,)).fetchone()
        if previous:
            return {"status": "created", "item_id": previous["item_id"]}
        # Only an approved board receives a short, redacted issue title; no employee identifier.
        description = redact(row["description"])
        for name in EMPLOYEE_NAMES.values():
            description = re.sub(r"\b(?:" + re.escape(name) + "|" + re.escape(name.split()[0]) + r")\b", "[REDACTED NAME]", description, flags=re.I)
        description = EMPLOYEE_ID.sub("[REDACTED EMPLOYEE ID]", description)
        item = create_item(ticket_id, row["category"], description)
        conn.execute(f"INSERT INTO monday_ticket_links(ticket_id,item_id) VALUES ({p},{p})", (ticket_id, item["item_id"]))
        return item

if __name__ == "__main__":
    mcp.run(transport="stdio")
