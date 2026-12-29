"""Read-only organizational department lookup and natural-language topic detection."""
import re

from clerix.storage import connection

DEPARTMENT_TOPIC = re.compile(r"\b(?:departments?|teams?|divisions?|internal mobility|internal transfers?)\b", re.I)
NAMED_MOVE = re.compile(r"\b(?:transfer|switch|move|join|change)\s+(?:to|from)\s+(?:the\s+)?(?:engineering|operations|people(?:\s+(?:team|operations))?|human resources|hr|it|finance|sales|marketing|customer support|legal|product|design)\b",re.I)
MOVE = re.compile(r"\b(?:chang\w*|switch\w*|transfer\w*|mov\w*|join\w*|rotat\w*|reassign\w*|shift\w*|internal mobility)\b", re.I)
LIST = re.compile(r"\b(?:list|show|which|what|available|other|all|how many|exist|options)\b", re.I)

CONTACT_TARGET = re.compile(r"\b(?:departments?|teams?|divisions?|manager|supervisor|team lead|boss|colleagues?|co[- ]?workers?|human resources|hr|(?-i:IT)|it support|it department|techn(?:ical)? support)\b", re.I)
# Communication intent is different from a question about an organizational record.
CONTACT_ACTION = re.compile(
    r"\b(?:talk|speak|chat|meet|communicate)\s+(?:directly\s+)?(?:to|with)\b|\bconnect\s+(?:directly\s+)?with\b"
    r"|\b(?:ask|contact|reach(?:\s+out\s+to)?|message|email|call)\s+(?:someone\s+(?:in|from|at)\s+)?(?:my\s+|our\s+|the\s+)?(?:department|team|division|manager|supervisor|colleague|coworker|boss|hr|human resources|it(?: support| department)?|technical support)\b"
    r"|\b(?:get|put|be)\s+(?:me\s+)?in touch\b|\bconnect\s+me\b"
    r"|\b(?:meeting|conversation|call)\s+with\b"
    r"|\b(?:send|pass|forward)\b.{0,35}\b(?:message|note|email)\b"
    r"|\b(?:contact details|contact information|contact person|point of contact)\b"
    r"|\b(?:who|whom)\b.{0,45}\b(?:contact|reach|talk|speak|message|call|email)\b", re.I,
)
NON_ORG_TEAM = re.compile(r"\b(?:microsoft teams|teams app|teams account|football team|cricket team|sports team)\b", re.I)
DEPARTMENT_IDENTITY = re.compile(
    r"\b(?:which|what)\s+(?:(?:current|assigned)\s+)?(?:department|team|division)\b.{0,45}\b(?:in|belong|assigned|part|work|member)\b"
    r"|\b(?:which|what)\b.{0,20}\b(?:department|team|division)\s+(?:am i|do i|is mine)\b"
    r"|\b(?:which|what|where)\b.{0,24}\b(?:belong|assigned)\b.{0,25}\b(?:department|team|division)\b"
    r"|\b(?:what(?:'s| is)|show(?: me)?|tell me|check|find|identify|confirm|display|which)\s+(?:the\s+)?(?:my|our|current|assigned|[\w'-]+(?:\s+[\w'-]+)?'s|e\d{3,6})\s+(?:(?:current|assigned)\s+)?(?:department|team|division)\b"
    r"|\b(?:what(?:'s| is)|show(?: me)?|tell me|check|find|identify|confirm|display)\s+(?:the\s+)?(?:department|team|division)\s+(?:of|for)\b"
    r"|^\s*(?:my|current|assigned)\s+(?:department|team|division)\s*[?.!]*$", re.I,
)


def workplace_contact_request(question):
    """Recognize contact/handoff intent, not a request to disclose contacts."""
    if NON_ORG_TEAM.search(question) and not re.search(r"\b(?:departments?|manager|hr|human resources|it support)\b", question, re.I):
        return False
    return bool(CONTACT_TARGET.search(question) and CONTACT_ACTION.search(question))


def department_identity_request(question):
    """Require affirmative record-lookup language rather than a topic mention."""
    if re.search(r"\b(?:department|team|division)(?:['’]s|\s+(?:policy|policies|head|lead|leader|manager|members?|contact|meeting|email|phone|structure|budget|projects?|responsibilities))\b", question, re.I):
        return False
    return bool(not NON_ORG_TEAM.search(question) and not workplace_contact_request(question)
                and DEPARTMENT_IDENTITY.search(question))


def department_request(question):
    """Recognize the topic, not an exact prewritten sentence."""
    if NAMED_MOVE.search(question):
        return "department_transfer"
    if not DEPARTMENT_TOPIC.search(question):
        return None
    if NON_ORG_TEAM.search(question) and not re.search(r"\bdepartments?\b", question, re.I):
        return None
    # Contact questions must not fall through to broad "which team" / move
    # rules merely because they also mention a team or another department.
    if workplace_contact_request(question):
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
