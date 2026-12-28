"""Persistent, redacted conversation history for the fixed demo account."""
import json
import uuid
from datetime import datetime, timezone

from clerix.guardrails import redact, normalize
from clerix.storage import connection

DEMO_EMPLOYEE = "E101"

def ensure_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS conversation_turns (
        turn_id VARCHAR(36) PRIMARY KEY,
        conversation_id VARCHAR(36) NOT NULL,
        employee_id VARCHAR(8) NOT NULL,
        question TEXT NOT NULL,
        response TEXT NOT NULL,
        channel VARCHAR(8) NOT NULL,
        created_at VARCHAR(32) NOT NULL
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS conversation_turns_owner_idx
        ON conversation_turns(employee_id, conversation_id, created_at)""")

def save_turn(conversation_id, employee_id, question, response, channel):
    if employee_id != DEMO_EMPLOYEE:
        raise ValueError("History is limited to the demo account")
    # Do not persist sensitive or injection text; retain the refusal and redacted normal questions.
    safe_question = ("[Restricted request]" if response["status"] in ("blocked", "denied")
                     else redact(normalize(question)))
    safe_response = {key: response.get(key) for key in ("answer", "status", "sources", "ticket")}
    with connection() as (conn, p):
        ensure_table(conn)
        conn.execute(f"""INSERT INTO conversation_turns
            (turn_id, conversation_id, employee_id, question, response, channel, created_at)
            VALUES ({','.join([p]*7)})""",
            (str(uuid.uuid4()), str(conversation_id), employee_id, safe_question,
             json.dumps(safe_response, ensure_ascii=False), channel,
             datetime.now(timezone.utc).isoformat()))

def list_conversations(employee_id=DEMO_EMPLOYEE):
    with connection() as (conn, p):
        ensure_table(conn)
        rows = conn.execute(f"""WITH ranked AS (
            SELECT conversation_id, question,
                ROW_NUMBER() OVER(PARTITION BY conversation_id ORDER BY created_at, turn_id) AS rn,
                MAX(created_at) OVER(PARTITION BY conversation_id) AS updated_at
            FROM conversation_turns WHERE employee_id={p}
        ) SELECT conversation_id, question, updated_at FROM ranked
          WHERE rn=1 ORDER BY updated_at DESC LIMIT 50""", (employee_id,)).fetchall()
        return [{"id": row["conversation_id"], "title": row["question"][:80],
                 "updated_at": row["updated_at"]} for row in rows]

def get_conversation(conversation_id, employee_id=DEMO_EMPLOYEE):
    with connection() as (conn, p):
        ensure_table(conn)
        rows = conn.execute(f"""SELECT question, response, channel, created_at
            FROM conversation_turns WHERE conversation_id={p} AND employee_id={p}
            ORDER BY created_at, turn_id""", (str(conversation_id), employee_id)).fetchall()
        return [{"question": row["question"], "response": json.loads(row["response"]),
                 "channel": row["channel"], "created_at": row["created_at"]} for row in rows]
