"""Domain vocabulary shared by guardrails, retrieval and intent routing.

These are topic concepts, not question/answer pairs. Answers always come from
the retrieved handbook, authorized employee records or a capability-limited tool.
"""
import re

from clerix.policy_reasoning import REMOTE_WORK

# Higher weights represent more specific topic signals. A general term such as
# "laptop" should never outrank "lost laptop" or "malware on laptop".
_TOPIC_PATTERNS = {
    "Annual leave": [
        (3, r"\b(?:annual leave|paid time off|paid leave|vacation|pto|carry\s*(?:over|forward)|roll\s*over|unused leave|unused holidays)\b"),
        (2, r"\b(?:time off|taking leave|leave request|leave application|holiday entitlement|break.{0,80}(?:apply|advance|request))\b"),
        (1, r"\b(?:leave|holidays?)\b"),
    ],
    "Sick leave": [
        (4, r"\b(?:sick\s*(?:leave|day|days|time)|unwell|called in (?:sick|ill)|illness|medical certificate|doctor(?:'s|’s)?\s+(?:note|certificate)|medical leave)\b"),
        (2, r"\b(?:sick|ill|fever|unwell)\b"),
    ],
    "Remote work and working hours": [
        (4, REMOTE_WORK.pattern),
        (3, r"\b(?:core collaboration hours|working hours|work hours|office hours|work schedule|core hours|online.{0,25}(?:hours|time)|hours.{0,40}(?:online|work|office)|flexible work)\b"),
    ],
    "Expense reimbursement": [
        (4, r"\b(?:expense(?:s)?|reimburse\w*|business trip|work trip|travel claim|expense claim|itemized receipt|expense report)\b"),
        (3, r"\b(?:claim(?:ing)?.{0,25}receipt|receipt.{0,25}claim|paid for.{0,35}(?:work|business)|work.{0,35}money back)\b"),
        (1, r"\b(?:receipt|reimbursement|claim)\b"),
    ],
    "Parental leave": [
        (4, r"\b(?:parental|maternity|paternity|pregnan\w*|expecting (?:a |my )?baby|new baby|childbirth|adoption leave|parenthood)\b"),
    ],
    "Payroll and payslips": [
        (4, r"\b(?:payroll|pay\s*slips?|salary discrepancy|salary error|incorrect salary|wrong salary|incorrect pay|wrong pay|salary issue)\b"),
    ],
    "Internal transfers and departments": [
        (4, r"\b(?:internal transfer\w*|internal mobility|department transfer\w*|switch department\w*|change department\w*|transfer.{0,35}department|department.{0,35}(?:transfer|change|switch|move))\b"),
        (2, r"\b(?:move|switch|change|transfer|join)\b.{0,50}\b(?:department|team|division)\b"),
    ],
    "Password reset and MFA": [
        (4, r"\b(?:password\w*|mfa|2fa|two[- ]factor|multi[- ]factor|verification code|one[- ]time (?:code|password)|account.{0,15}locked|locked.{0,15}(?:account|out)|forgot.{0,25}(?:login|passcode))\b"),
        (3, r"\b(?:cannot|can't|can’t|unable to|unable)\s+(?:log|sign)\s*in\b"),
        (2, r"\b(?:login|log in|sign in|account access)\b"),
    ],
    "VPN and remote access": [
        (5, r"\b(?:vpn|virtual private network)\b"),
        (4, r"\b(?:remote access|corporate network|company network|office network)\b"),
    ],
    "Lost or stolen devices": [
        (5, r"\b(?:lost|stolen|misplaced|missing|left behind)\b.{0,45}\b(?:laptop|computer|device|phone|tablet)\b|\b(?:laptop|computer|device|phone|tablet)\b.{0,45}\b(?:lost|stolen|misplaced|missing)\b"),
        (3, r"\b(?:device theft|laptop theft|stolen equipment|lost equipment)\b"),
    ],
    "Software installation": [
        (4, r"\b(?:install\w*|download\w*)\b.{0,60}\b(?:software|app\w*|application\w*|program\w*|tool\w*)\b|\b(?:software|app\w*|application\w*|program\w*)\b.{0,60}\b(?:install\w*|download\w*|approved|catalog)\b"),
        (3, r"\b(?:software portal|approved software|application catalog|software installation|business applications)\b"),
        (1, r"\b(?:software)\b"),
    ],
    "Hardware replacement": [
        (4, r"\b(?:hardware|peripheral\w*|keyboard|monitor|mouse|printer|cracked screen|broken screen|screen.{0,25}(?:cracked|broken|damaged)|repair|replacement|faulty equipment|charger|battery|headset|broken display|power adapter)\b"),
        (3, r"\b(?:laptop|computer|device|screen)\b.{0,45}\b(?:broken|faulty|damaged|won't start|won’t start|not working|stopped working|crashed|cracked|replace)\b"),
        (1, r"\b(?:laptop|computer|device|equipment)\b"),
    ],
    "Security incidents": [
        (5, r"\b(?:phishing|malware|ransomware|security incident|suspicious (?:email|account|link|message)|compromised account|computer.{0,35}virus|virus.{0,25}computer|infected.{0,25}(?:computer|device))\b"),
        (3, r"\b(?:suspicious|malicious|unusual)\b.{0,50}\b(?:email|link|message|attachment|login|account)\b"),
    ],
    "Network and Wi-Fi troubleshooting": [
        (4, r"\b(?:wi[- ]?fi|no internet|internet connection|network outage|connection drops|connectivity problem\w*|network issue\w*|internet.{0,25}(?:slow|down|disconnect\w*))\b"),
    ],
    "Email and collaboration access": [
        (4, r"\b(?:work email|company email|corporate email|outlook|microsoft teams|teams app|collaboration tools|mailbox|calendar invite\w*)\b"),
        (3, r"\bemail\b.{0,25}\b(?:access|sign in|log in|not working)\b"),
    ],
    "IT support ticket process": [
        (4, r"\b(?:how|where|can i|should i)\b.{0,55}\b(?:create|raise|file|submit|log|open)\b.{0,35}\b(?:tickets?|support request\w*)\b"),
        (2, r"\b(?:technical support|service desk|it support process|ticket process)\b"),
    ],
    "HR portal and employee information": [
        (4, r"\b(?:update|change|correct|edit)\b.{0,55}\b(?:personal information|contact details|personal (?:email|phone|address)|bank details|employee record\w*|employee information)\b"),
        (3, r"\b(?:hr portal|employee information update|hr request)\b"),
    ],
    "Onboarding and workplace support": [
        (4, r"\b(?:onboard\w*|orientation|new employee|new hire|first day at work|joining documents|workplace procedures)\b"),
    ],
}
COMPILED = {title: [(weight, re.compile(pattern, re.I)) for weight, pattern in patterns]
            for title, patterns in _TOPIC_PATTERNS.items()}

# These are workplace questions for which the demo may not have data. They are
# in domain, but must not be treated as permission to invent a policy.
UNSUPPORTED_TOPIC = re.compile(
    r"\b(?:bereavement|sabbatical|jury duty|pet insurance|gym membership|relocation|overtime|"
    r"public holidays?|holiday calendar|notice period|probation|stock options|bonus|gratuity|"
    r"promotion criteria|performance appraisal|performance review|health insurance|retirement benefit|office parking|employee benefits|benefits package|training allowance)\b", re.I,
)
WORKPLACE_TOPIC = re.compile(
    r"\b(?:employee|company|workplace|hr|it support|manager|department|internal transfer|"
    r"onboarding|offboarding|employment|workplace benefit|career progression|work laptop|"
    r"company policy|support request|helpdesk request|service desk|technical support)\b", re.I,
)

def policy_topics(question):
    ranking = []
    for section, patterns in COMPILED.items():
        weights = [weight for weight, pattern in patterns if pattern.search(question)]
        if weights:
            ranking.append((section, max(weights) + min(.5, (len(weights)-1)*.15)))
    return sorted(ranking, key=lambda row: row[1], reverse=True)

def has_policy_topic(question):
    return bool(policy_topics(question))

def workplace_scope(question):
    return has_policy_topic(question) or bool(WORKPLACE_TOPIC.search(question) or UNSUPPORTED_TOPIC.search(question))
