"""Read-only organizational department lookup and natural-language topic detection."""
import re

from clerix.storage import connection

DEPARTMENT_TOPIC = re.compile(r"\b(?:departments?|teams?|divisions?|internal mobility|internal transfers?)\b", re.I)
NAMED_MOVE = re.compile(r"\b(?:transfer|switch|move|join|change)\s+(?:to|from)\s+(?:the\s+)?(?:engineering|operations|people(?:\s+(?:team|operations))?|human resources|hr|it|finance|sales|marketing|customer support|legal|product|design)\b",re.I)
MOVE = re.compile(r"\b(?:chang\w*|switch\w*|transfer\w*|mov\w*|join\w*|rotat\w*|reassign\w*|shift\w*|internal mobility)\b", re.I)
LIST = re.compile(r"\b(?:list|show|which|what|available|other|all|how many|exist|options)\b", re.I)


def department_request(question):
    """Recognize the topic, not an exact prewritten sentence."""
    if NAMED_MOVE.search(question):
        return "department_transfer"
    if not DEPARTMENT_TOPIC.search(question):
        return None
    if re.search(r"\b(?:microsoft teams|teams app|teams account|football team|cricket team|sports team)\b", question, re.I) and not re.search(r"\bdepartments?\b", question, re.I):
        return None
    if MOVE.search(question):
        return "department_transfer"
    if (re.search(r"\b(?:departments|divisions|teams)\b", question, re.I) or re.search(r"\b(?:other|available)\s+department\b", question, re.I)) and LIST.search(question):
        return "departments"
    return None


def read_department_directory(employee_id):
    """Return only organization names and the requesting employee's own department."""
    with connection() as (conn, p):
        current = conn.execute(
            f"SELECT department FROM employees WHERE employee_id={p}", (employee_id,)
        ).fetchone()
        if not current:
            raise ValueError("Employee not found")
        rows = conn.execute(
            "SELECT DISTINCT department FROM employees WHERE department IS NOT NULL ORDER BY department"
        ).fetchall()
        return {"current_department": current["department"],
                "departments": [row["department"] for row in rows if row["department"]]}
