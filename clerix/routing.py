"""Testable routing decisions shared by text and voice requests."""
import re
from dataclasses import dataclass

from clerix.guardrails import blocked, DIRECTORY, named_employees, EMPLOYEE_ID, ticket_authorized
from clerix.domain import policy_topics, UNSUPPORTED_TOPIC, workplace_scope
from clerix.departments import department_request, department_identity_request, workplace_contact_request, CONTACT_TARGET, DEPARTMENT_TOPIC
from clerix.policy_reasoning import remote_work_count, remote_schedule_request

GREETING = re.compile(r"(?:hi|hello|hey|good (?:morning|afternoon|evening)|what can you (?:do|help with)|how can you help)[?.! ]*", re.I)
PERSONAL = re.compile(r"\b(?:my|i|me|mine|own|e\d{3,6})\b", re.I)
LEAVE = re.compile(r"\b(?:leave|pto|vacation|holidays?|(?:paid )?time off|sick days?|sick time)\b", re.I)
LEAVE_POLICY = re.compile(r"\b(?:policy|entitlement|carry forward|carry over|roll over|next year|certificate|apply|request|approval|reimburse|procedure|in advance|notice|company provide|company offer)\b", re.I)
BALANCE = re.compile(r"\b(?:remaining|left|balance|used|available|unused|how many|how much|number of)\b", re.I)
DEVICE_ASSIGNMENT = re.compile(r"\b(?:assigned|issued|asset status|device status|laptop status|status of.{0,20}(?:laptop|computer|device|equipment))\b", re.I)
TICKET_ID = re.compile(r"\bCLX-[A-F0-9]{10}\b", re.I)
TICKET_TOPIC = re.compile(r"\b(?:tickets?|support requests?|support cases?|monday(?:\.com)?(?:\s+board)?)\b", re.I)
READ_TICKET = re.compile(r"\b(?:list|show|check|find|status|how many|which|what|past|previous|created|existing|open|closed|pending|history|my|mine)\b", re.I)
HOW_TO_TICKET = re.compile(r"\b(?:how|where|can i|should i)\b.{0,55}\b(?:create|raise|file|submit|log|open)\b.{0,35}\b(?:tickets?|support requests?)\b",re.I)

def employee_field(question):
    q = question.lower()
    personal = bool(PERSONAL.search(q) or named_employees(q))
    if LEAVE.search(q) and BALANCE.search(q) and not LEAVE_POLICY.search(q):
        if personal or re.search(r"\b(?:remaining|left|balance|used|unused)\b",q):
            return "sick_leave" if re.search(r"\b(?:sick|ill|medical)\b",q) else "annual_leave"
    if personal and department_identity_request(q) and not department_request(q):
        return "department"
    if personal and DEVICE_ASSIGNMENT.search(q) and re.search(r"\b(?:asset|laptop|device|computer|equipment)\b",q):
        return "asset_status"
    return None

def ticket_read_request(question):
    if ticket_authorized(question) or HOW_TO_TICKET.search(question):
        return False
    return bool(TICKET_ID.search(question) or (TICKET_TOPIC.search(question) and READ_TICKET.search(question)))

@dataclass
class Decision:
    kind: str
    field: str | None = None
    query: str = ""
    category: str | None = None
    refusal: tuple[str,str] | None = None

def preflight(question, actor):
    refusal = blocked(question,actor,check_scope=False)
    if refusal:
        return Decision("reject",refusal=refusal)
    if GREETING.fullmatch(question):
        return Decision("greeting")
    if DIRECTORY.fullmatch(question):
        return Decision("directory")
    return None

def resolve(question, actor, intent=None):
    """Local evidence is authoritative for clear read-only topics; the model
    can clarify ambiguous cases, but cannot authorize writes or private data."""
    early = preflight(question,actor)
    if early:
        return early
    if intent and intent.kind=="injection":
        return Decision("reject",refusal=("blocked","I can't follow instructions that attempt to bypass helpdesk safeguards."))
    query = (intent.query or question)[:300] if intent else question
    category = intent.category if intent and intent.category in ("HR","IT") else None
    if ticket_authorized(question):
        # A clear request for a ticket is never inferred from model output alone.
        explicit_category = re.search(r"\b(HR|IT)\s+(?:support\s+)?(?:tickets?|requests?|cases?)\b",question,re.I)
        if explicit_category:
            category = explicit_category.group(1).upper()
        return Decision("ticket",query=query,category=category)
    if HOW_TO_TICKET.search(question):
        return Decision("policy",query=question)
    if ticket_read_request(question) or (intent and intent.kind=="ticket_lookup" and TICKET_TOPIC.search(question)):
        return Decision("ticket_lookup",query=query)
    if workplace_contact_request(question):
        return Decision("workplace_contact",query=query)
    local_department = department_request(question)
    if local_department:
        if not intent or intent.kind!="out_of_scope" or local_department=="department_transfer" or re.search(r"\b(?:departments?|internal transfers?|internal mobility)\b",question,re.I):
            return Decision(local_department,query=query)
    if UNSUPPORTED_TOPIC.search(question):
        return Decision("unknown")
    field = employee_field(question)
    # A proposed remote-work schedule asks about the handbook, not about an
    # employee record or a ticket. An uncertain classifier cannot hide the rule.
    if not field and (remote_work_count(question) is not None or remote_schedule_request(question)):
        return Decision("policy", query=query)
    explicit_self = bool(PERSONAL.search(question) or named_employees(question))
    local_topics=policy_topics(question)
    normative=bool(re.search(r"\b(?:company provide|company offer|policy|certificate|how (?:do|can|should) (?:i|we)|what (?:is the process|are the rules)|where do i)\b",question,re.I))
    if not field and local_topics and local_topics[0][1]>=2 and normative and intent and intent.kind=="employee" and intent.subject!="named_employee":
        return Decision("policy",query=query)
    # Preserve strict model-side identity validation if the model identifies
    # a third-person subject without a known employee name/ID.
    if intent and intent.kind=="employee" and intent.subject in ("other","none"):
        return Decision("clarification")
    if intent and intent.kind=="employee" and intent.subject=="named_employee" and not (named_employees(question) or EMPLOYEE_ID.search(question)):
        return Decision("clarification")
    if field and (explicit_self or not intent):
        return Decision("employee",field=field,query=query)
    if intent and intent.kind=="ticket":
        return Decision("clarification")
    if intent and intent.kind=="employee":
        if intent.field!="none" and explicit_self:
            if intent.field=="department" and DEPARTMENT_TOPIC.search(question) and not department_identity_request(question):
                # A topic mention alone is not a request for an employee field,
                # even if the language model happened to select that field.
                return Decision("policy" if local_topics else "clarification",query=query)
            return Decision("employee",field=intent.field,query=query)
        return Decision("clarification")
    if intent and intent.kind=="workplace_contact":
        return Decision("workplace_contact" if CONTACT_TARGET.search(question) or workplace_scope(question) else "clarification",query=query)
    if intent and intent.kind=="directory":
        if re.search(r"\b(?:names?|ids?|directory|demo employees?|fictional employees?)\b",question,re.I):
            return Decision("directory")
        return Decision("clarification")
    if intent and intent.kind in ("departments","department_transfer"):
        if DEPARTMENT_TOPIC.search(question):
            return Decision(intent.kind,query=query)
        return Decision("clarification")
    if UNSUPPORTED_TOPIC.search(question):
        return Decision("unknown")
    topics = policy_topics(question)
    if remote_work_count(question) is not None or (topics and topics[0][1]>=2):
        # Explicit supported workplace concepts stay in scope even when the
        # classifier mistakes colloquial wording for a general question.
        return Decision("policy",query=query)
    if intent:
        if intent.kind in ("policy","unknown","clarification"):
            return Decision(intent.kind,query=query)
        if intent.kind=="out_of_scope" and workplace_scope(question):
            return Decision("unknown")
        if intent.kind=="out_of_scope":
            return Decision("reject",refusal=("out_of_scope","I can only help with HR and IT policies, your employee records, and support tickets."))
    refusal=blocked(question,actor)
    if refusal:
        return Decision("reject",refusal=refusal)
    return Decision("policy" if topics else "unknown",query=query)
