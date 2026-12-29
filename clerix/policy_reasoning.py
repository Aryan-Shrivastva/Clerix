"""Small, deterministic reasoning helpers over retrieved policy evidence."""
import re

# Normalize domain terminology instead of matching complete user questions.
REMOTE_WORK = re.compile(
    r"\b(?:work(?:ing)?\s+(?:(?:from|at)\s+(?:my\s+)?home|remotely)|remote\s+work(?:ing)?|"
    r"home[-\s]based\s+work(?:ing)?|telecommut(?:e|ing)|telework(?:ing)?|wfh|"
    r"(?:do|doing)\s+(?:my|our)\s+(?:job|work)\s+from\s+home|"
    r"stay(?:ing)?\s+(?:at\s+)?home\s+and\s+work(?:ing)?)\b",
    re.I,
)
_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "a couple of": 2,
}
# Accept common compound number words as well as digits.
_TENS = {"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,"seventy":70,"eighty":80,"ninety":90}
for word,value in _TENS.items():
    _NUMBERS[word]=value
    for unit in ("one","two","three","four","five","six","seven","eight","nine"):
        _NUMBERS[word+" "+unit]=value+_NUMBERS[unit]
        _NUMBERS[word+"-"+unit]=value+_NUMBERS[unit]
NUMBER = r"(?:\d{1,3}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r")"
WEEKLY_COUNT = re.compile(
    rf"\b(?P<count>{NUMBER})\s+(?:days?|times?)\s+(?:a|per|each|every|in a)\s+week\b"
    rf"|\b(?P<weekly>{NUMBER})\s+(?:days?|times?)\s+weekly\b",
    re.I,
)
WEEKLY_ONCE = re.compile(r"\b(once|twice|thrice)\s+(?:(?:a|per|each|every)\s+week|weekly)\b", re.I)
LIMIT = re.compile(r"\b(?:up to|at most|a maximum of)\s+(?P<maximum>\d+)\s+days?\s+per\s+week\b", re.I)
WEEK_REFERENCE = re.compile(
    r"\b(?:(?:this|next|coming|upcoming|following|current)\s+(?:work\s*)?week|"
    r"(?:entire|whole|full)\s+(?:(?:this|next|coming)\s+)?(?:work\s*)?week|"
    r"all\s+(?:of\s+)?(?:(?:this|next|the)\s+)?(?:work\s*)?week|"
    r"(?:for|throughout)\s+(?:a|one|the)\s+(?:work\s*)?week|"
    r"monday\s*(?:to|through|until|[-–])\s*friday|every\s+(?:working day|weekday))\b", re.I,
)
SCHEDULE_REQUEST = re.compile(
    r"\b(?:can|could|may|should|allowed|permit\w*|possible|want|wish|need|plan\w*|"
    r"would like|hoping|request\w*|arrange\w*|take|approval|prefer)\b", re.I,
)
# A remote-access or work-hours question may happen to mention the same week,
# but is not necessarily asking about the number of permitted remote days.
OTHER_REMOTE_TOPIC = re.compile(
    r"\b(?:vpn|password|login|log in|sign in|network|working hours|work hours|office hours|"
    r"collaboration hours|what time|start time|internet|wifi|wi-fi|equipment)\b", re.I,
)


def remote_schedule_request(question):
    return bool(REMOTE_WORK.search(question) and WEEK_REFERENCE.search(question)
                and SCHEDULE_REQUEST.search(question) and not OTHER_REMOTE_TOPIC.search(question))


def remote_work_count(question):
    """Return a proposed weekly frequency only when the remote-work topic is clear."""
    if not REMOTE_WORK.search(question) or OTHER_REMOTE_TOPIC.search(question):
        return None
    matches = list(WEEKLY_COUNT.finditer(question))
    single = WEEKLY_ONCE.search(question)
    # Avoid guessing if a question discusses multiple quantities or a range.
    if len(matches) > 1 or (matches and single) or re.search(rf"\b{NUMBER}\s*(?:[-–]|to|or)\s*{NUMBER}\b", question, re.I):
        return None
    if matches:
        value = (matches[0]["count"] or matches[0]["weekly"]).lower()
        return int(value) if value.isdigit() else _NUMBERS[value]
    if single:
        return {"once": 1, "twice": 2, "thrice": 3}[single[1].lower()]
    if remote_schedule_request(question) and not re.search(r"\b(?:leave|sick|vacation|office days?|training|meetings?|already|remaining|additional)\b", question, re.I):
        # A number of days during a particular week refers to the same weekly
        # allowance. Do not infer a quantity from an ambiguous time span.
        return single_day_count(question)
    return None


def weekly_allowance_answer(question, policy):
    """Compare the request to a numeric limit read from the retrieved source, not a baked-in answer."""
    count = remote_work_count(question)
    schedule = remote_schedule_request(question)
    if (count is None and not schedule) or not REMOTE_WORK.search(policy["section"]):
        return None
    # The actual handbook sets the limit. Preserve its qualifying conditions verbatim.
    sentences = re.split(r"(?<=[.!?])\s+", policy["text"])
    for sentence in sentences:
        match = LIMIT.search(sentence)
        if not match:
            continue
        maximum = int(match["maximum"])
        if count is None:
            if re.search(r"\bhow many (?:working )?days\b", question, re.I):
                return sentence + " Follow the approval conditions in this rule for your chosen days."
            # "Next week" may mean the full week or only selected days. Answer
            # both interpretations instead of inventing a schedule or an exception.
            if maximum < 5 and re.search(r"\bmonday\s+to\s+friday\b", policy["text"], re.I):
                return ("If you mean working from home for the entire Monday-to-Friday workweek, "
                        "no, five days would exceed the standard weekly remote-work limit. "
                        + sentence + " If you mean only some days, follow the conditions in that rule. "
                        "The handbook does not confirm approval for an exception.")
            return ("For a full-week or partial-week arrangement, the standard policy is: " + sentence
                    + " Whether your specific schedule is permitted depends on the conditions in that rule.")
        # For questions discussing unusual exceptions/conditions, cite the standard rule
        # rather than promise that a requested arrangement is approved.
        if re.search(r"\b(?:without|exception|unless|emergency|special|medical|disability|not|never)\b", question, re.I):
            return "The standard policy is: " + sentence
        if count > maximum:
            return f"No, {count} days exceeds the standard weekly remote-work limit. " + sentence
        return f"{count} days is within the standard weekly remote-work limit. " + sentence
    return None


DAY_COUNT = re.compile(rf"\b(?P<count>{NUMBER})\s+(?:(?:consecutive|working|business|calendar|annual|sick|paid|leave)\s+)*days?\b", re.I)

def single_day_count(question):
    matches = list(DAY_COUNT.finditer(question))
    if len(matches)!=1 or re.search(rf"\b{NUMBER}\s*(?:[-–]|to|or)\s*{NUMBER}\b",question,re.I):
        return None
    value=matches[0]["count"].lower()
    return int(value) if value.isdigit() else _NUMBERS[value]

def bounded_policy_answer(question, policy):
    """Compare a requested quantity with a retrieved policy constraint.
    Do not infer exact policy coverage from unrelated numbers or ambiguous timing.
    """
    weekly=weekly_allowance_answer(question,policy)
    if weekly:
        return weekly
    count=single_day_count(question)
    if count is None:
        return None
    section=policy["section"]
    clauses=re.split(r"(?<=[.!?])\s+",policy["text"])
    if section=="Annual leave":
        if re.search(r"\b(?:carry (?:forward|over)|roll over|next year|following year)\b",question,re.I):
            pattern=re.compile(r"\bup to (\d+) unused annual leave days\b",re.I)
            for clause in clauses:
                match=pattern.search(clause)
                if match:
                    limit=int(match[1])
                    return (f"{count} days exceeds the standard carry-forward allowance. " if count>limit else f"{count} days is within the standard carry-forward allowance. ")+clause
        if re.search(r"\b(?:before|in advance|notice|ahead)\b",question,re.I):
            for clause in clauses:
                match=re.search(r"at least (\d+) working days before",clause,re.I)
                if match:
                    limit=int(match[1])
                    return ("That does not meet the standard notice requirement. " if count<limit else "The required notice is measured in working days. ")+clause
    if section=="Sick leave" and (re.search(r"\b(?:certificate|doctor|medical note)\b",question,re.I) or re.search(r"\b(?:sick|ill|unwell|absent)\b.{0,25}\bfor\b",question,re.I)):
        for clause in clauses:
            match=re.search(r"longer than (\d+) consecutive working days",clause,re.I)
            if match:
                limit=int(match[1])
                prefix=(f"If those {count} days are consecutive working days, a certificate is required. " if count>limit
                        else f"An absence of {count} consecutive working days does not exceed the standard certificate threshold. ")
                return prefix+clause
    if section in ("Annual leave","Sick leave") and re.search(r"\b(?:can i (?:take|use)|allowed|entitlement|provide|offer|yearly|per year)\b",question,re.I):
        for clause in clauses:
            match=re.search(r"receive (\d+) (?:days of paid annual leave|paid sick leave days)",clause,re.I)
            if match:
                limit=int(match[1])
                return (f"{count} days exceeds the standard annual entitlement. " if count>limit else f"{count} days is within the standard annual entitlement. ")+clause+" Your actual available balance and approvals may differ."
    if section=="Expense reimbursement" and re.search(r"\b(?:after|within|ago|past|late|deadline|since)\b",question,re.I):
        for clause in clauses:
            match=re.search(r"within (\d+) calendar days of purchase",clause,re.I)
            if match:
                limit=int(match[1])
                return (f"{count} days since purchase exceeds the standard claim deadline. " if count>limit else f"{count} days since purchase is within the standard claim deadline. ")+clause
    return None
