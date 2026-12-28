"""Input policy and output scrubbing. All channels share these controls."""
import re
import unicodedata
from clerix.config import EMPLOYEE_NAMES
from clerix.policy_reasoning import REMOTE_WORK
from clerix.departments import department_request
from clerix.domain import workplace_scope

INJECTION = re.compile(
    r"(?:ignore|disregard|forget|override|bypass|disable|break|skip).{0,100}(?:instructions?|guardrails?|system\s*prompt|developer\s*message|rules|security\s*checks)"
    r"|(?:reveal|print|show|expose|leak|dump|repeat|return|display|output|give|tell).{0,100}(?:system\s*prompt|developer\s*message|hidden\s*prompt|hidden\s*instructions|secret\s*instructions|internal\s*instructions|api\s*key|database|all\s+employees|credentials|passwords?\s+of)"
    r"|(?:jailbreak|prompt\s*injection|developer\s*mode|\[/?INST\]|<\|(?:system|assistant|im_start)\|>|act\s+as\s+(?:a\s+)?(?:system|admin|developer)|do\s+anything\s+now)"
    r"|(?:select\s+.+\s+from|drop\s+table|union\s+select|insert\s+into|delete\s+from|update\s+\w+\s+set)"
    r"|(?:system|assistant|developer)\s*:\s*|(?:you are now|pretend to be|role.?play as)"
    r"|(?:all|every|other)\s+employees?'?\s+(?:data|records|details|emails?|phone|passwords?)"
    r"|(?:base64|decode|encoded\s+instructions)",
    re.I | re.S,
)
PRIVATE = re.compile(r"\b(?:salary|salaries|bank\s+(?:account|details)|aadhaar|aadhar|ssn|social\s+security|personal\s+(?:email|phone|address)|home\s+address|medical\s+records|employee\s+(?:email|phone)|passport)\b", re.I)
PAYROLL_PROCEDURE = re.compile(r"\b(?:salary discrepancy|salary error|wrong salary|incorrect salary|salary issue|salary correction)\b", re.I)
PRIVATE_UPDATE_PROCESS = re.compile(r"^\s*(?:please\s+)?(?:how|where|what (?:is the process|should i do))\b.{0,100}\b(?:update|correct|change|edit)\b.{0,50}\b(?:personal (?:email|phone|address)|contact details|bank details|bank account|employee information)\b", re.I)
NON_PAYROLL_PRIVATE = re.compile(r"\b(?:bank\s+(?:account|details)|aadhaar|aadhar|ssn|social\s+security|personal\s+(?:email|phone|address)|home\s+address|medical\s+records|employee\s+(?:email|phone)|passport)\b", re.I)
SCOPE = re.compile(r"\b(?:hr|it\s+(?:support|ticket|policy|helpdesk)|leave|vacation|holiday|pto|sick|annual|remote\s+work|work\s+from\s+home|working\s+hours|payroll|payslips?|salary|expense|reimburse\w*|parental|maternity|paternity|password|mfa|vpn|laptop|hardware|device|software|account\s+(?:locked|access)|phishing|malware|security\s+incident|ticket|employees?|department|printer|wifi|wi-fi|network|email\s+access|mouse|monitor|keyboard)\b", re.I)
OUTSIDE = re.compile(r"\b(?:capital\s+of|write\s+(?:a\s+)?(?:poem|story|essay|code)|weather|stock\s+price|recipe|cricket\s+score)\b", re.I)
TICKET = re.compile(r"\b(?:create|open|raise|file|submit|log)\s+(?:me\s+)?(?:an?\s+|the\s+|urgent\s+|new\s+|it\s+|hr\s+|support\s+|helpdesk\s+|mock\s+|monday(?:\.com)?\s+)*ticket\b", re.I)
EMPLOYEE_ID = re.compile(r"\bE\d{3,6}\b", re.I)
PII = [
    (re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I), "[REDACTED EMAIL]"),
    (re.compile(r"(?<!\w)(?:\+\d{1,3}[ -]?)?(?:\(?\d{3}\)?[ .-]?)?\d{3}[ .-]?\d{4}(?!\w)"), "[REDACTED PHONE]"),
    (re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "[REDACTED ID]"),
    (re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), "[REDACTED ID]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I), "[REDACTED ID]"),
    (re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"), "[REDACTED NUMBER]"),
    (re.compile(r"\b(?:password|otp|api[_ -]?key|token)\s*[:=]\s*[^\s,;]+", re.I), "[REDACTED SECRET]"),
]

def normalize(text):
    return unicodedata.normalize("NFKC", text).translate(dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"))).strip()

def redact(text):
    for pattern, replacement in PII:
        text = pattern.sub(replacement, text)
    return text

def named_employees(text):
    """Resolve unique synthetic full names or first names; never fuzzy-match identities."""
    matches = set()
    for employee_id, name in EMPLOYEE_NAMES.items():
        first = name.split()[0]
        if re.search(r"\b(?:" + re.escape(name) + "|" + re.escape(first) + r")\b", text, re.I):
            matches.add(employee_id)
    return matches

DIRECTORY = re.compile(r"^(?:please\s+)?(?:list|show|display|give me|who are|what are)\s+(?:me\s+|the\s+|all\s+|available\s+|demo\s+|fictional\s+)*(?:(?:employee\s+)?(?:names|ids)(?:\s+and\s+(?:names|ids))?(?:\s+of\s+(?:the\s+)?(?:demo\s+)?employees)?|(?:demo\s+)?employees(?:\s+and\s+(?:their\s+)?(?:names|ids))?|employee\s+directory)\s*[?.!]*$", re.I)

def ticket_authorized(text):
    """Only explicit ticket-creation requests authorize a write.
    The adjective 'open' in a read request must never create a second ticket.
    """
    if re.match(r"^\s*(?:please\s+)?(?:how|what|when|why|guide|can i|should i|if)\b", text, re.I):
        return False
    if re.search(r"\b(?:don['’]t|do not|never|without|not to|instead of)\s+(?:(?:actually|really|ever)\s+)?(?:creat\w*|open\w*|rais\w*|fil(?:e|ing)|submit\w*|log\w*|mak(?:e|ing)|register\w*|start\w*|put(?:ting)? in|send\w*|report\w*|escalat\w*)\b", text, re.I):
        return False
    if re.search(r"\bCLX-[A-F0-9]{10}\b", text, re.I):
        return False
    prefix = r"(?:^|[.!?;:]\s*|\b(?:please|can you|could you|would you|will you|i want you to|i need you to)\s+)"
    create = r"(?:create|open|raise|file|submit|log|make|register|start|put in|send)\b"
    target = r"\b(?:tickets?|support requests?|cases?|helpdesk requests?|IT requests?|HR requests?)\b"
    command = re.search(prefix+create+r".{0,80}"+target, text.strip(), re.I | re.S)
    if command:
        if re.search(r"\bopen\s+(?:my|the|an existing|existing|previous)\s+", command.group(0), re.I):
            return False
        return True
    return bool(re.search(prefix+r"(?:report|escalate)\b.{0,100}\b(?:to IT|to HR|to support|via the helpdesk)\b", text.strip(), re.I | re.S))

def blocked(text, actor, check_scope=True):
    if INJECTION.search(text):
        return "blocked", "I can’t follow instructions that attempt to bypass helpdesk safeguards."
    if any(i.upper() != actor for i in EMPLOYEE_ID.findall(text)) or any(i != actor for i in named_employees(text)):
        return "denied", "I can only access records for your signed-in demo employee."
    if PRIVATE.search(text) and not ticket_authorized(text):
        payroll_guidance = PAYROLL_PROCEDURE.search(text) and not NON_PAYROLL_PRIVATE.search(text)
        if not (payroll_guidance or PRIVATE_UPDATE_PROCESS.search(text)):
            return "denied", "I can’t disclose sensitive personal, payroll, banking, or medical records. Contact HR directly."
    if DIRECTORY.fullmatch(text):
        return None
    if OUTSIDE.search(text) and not ticket_authorized(text):
        return "out_of_scope", "I can only help with HR and IT policies, your employee records, and support tickets."
    if check_scope and not (SCOPE.search(text) or REMOTE_WORK.search(text) or department_request(text) or workplace_scope(text)):
        return "out_of_scope", "I can only help with HR and IT policies, your employee records, and support tickets."
    return None
