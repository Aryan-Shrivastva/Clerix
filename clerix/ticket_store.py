"""Read-only ticket queries scoped to the current demo employee."""
from clerix.storage import connection
from clerix.guardrails import redact

def read_employee_tickets(employee_id):
    with connection() as (conn,p):
        counts = conn.execute(
            f"SELECT category,status,COUNT(*) AS count FROM tickets WHERE employee_id={p} GROUP BY category,status",
            (employee_id,)
        ).fetchall()
        rows = conn.execute(
            f"SELECT ticket_id,category,status,description,created_at FROM tickets WHERE employee_id={p} ORDER BY created_at DESC,ticket_id DESC LIMIT 50",
            (employee_id,)
        ).fetchall()
        if p=="%s":
            exists=bool(conn.execute("SELECT to_regclass('monday_ticket_links') AS relation").fetchone()["relation"])
        else:
            exists=bool(conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='monday_ticket_links'").fetchone())
        synced=set()
        if exists:
            linked=conn.execute(
                f"SELECT l.ticket_id FROM monday_ticket_links l JOIN tickets t ON l.ticket_id=t.ticket_id WHERE t.employee_id={p}",
                (employee_id,)
            ).fetchall()
            synced={row["ticket_id"] for row in linked}
        return {"counts":[dict(row) for row in counts],
                "tickets":[{**dict(row),"description":redact(row["description"]),
                            "created_at":str(row["created_at"]),
                            "monday_synced":row["ticket_id"] in synced} for row in rows]}
