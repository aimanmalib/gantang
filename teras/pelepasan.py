"""Whether an order may be released, by the rules the question states itself: the state it must have, the sum that was approved, the cost centre it must be charged to."""
import re

from teras.pesanan import CUR, NUM, amount, money

ASKS = re.compile(r"\b(?:can|may|should|could)\b[^.?;]{0,40}\b(?:releas\w+|go out|be sent|be placed)\b[^.?;]{0,30}\?|\brelease or hold\b|\bhold or release\b", re.I)
TOTAL = re.compile(rf"\b(?:signed|totals?|value|worth|amount)\b[^.;\d]{{0,30}}?(?:{CUR}|[A-Z]{{3}}\s?)({NUM})", re.I)
ONLY = re.compile(r"\bonly\s+(?:(?:orders?|POs?)\s+(?:that\s+are\s+|in\s+(?:the\s+)?(?:state|status)\s+)?[\"'`]?(\w+)"
                  r"|[\"'`]?(\w+)[\"'`]?\s+(?:orders?|POs?))\b[^.;]{0,30}\breleas\w+", re.I)
STATE = re.compile(r"\b(?:state|status)\s*(?:is|was|:|=|shows|reads)\s*(?:now\s+)?[\"'`]?(\w+)", re.I)
AGAIN = re.compile(r"\b(?:re-?opened|reopen(?:ing)?\s+(?:event|entry|record))\b", re.I)
NONE = re.compile(r"\b(?:no|not|never|none|nothing|without)\b", re.I)
APPROVED = re.compile(rf"\b(?:approved|approval|authori[sz]ed|reserved|limit|budget|ceiling)\b[^.;\d]{{0,40}}?(?:{CUR}|[A-Z]{{3}}\s?)?({NUM})(?![\w%-])", re.I)
CENTRE = re.compile(r"\b(?:requires?|must\s+(?:use|be\s+charged\s+to|go\s+to)|needs?|only)\s+(?:the\s+)?"
                    r"(?:cost\s+cent(?:re|er)|account|budget\s+code|cost\s+code)\s+([\w-]*\d[\w-]*)", re.I)
CHARGE = re.compile(rf"(?:{CUR}|\b[A-Z]{{3}}\s?)({NUM})\s+(?:to|on|against|under)\s+(?:cost\s+cent(?:re|er)\s+)?([A-Z][\w-]*\d[\w-]*)")
EXCEPTION = re.compile(r"\bexception\b", re.I)
SUM = re.compile(r"\b(?:what|state|give|report|name|include|with)\b[^.?;:]{0,30}\btotal\b(?!\s*(?:is|was|:|of\s+\d))|\bhow much\b", re.I)   # the total is asked as well
RULE = re.compile(r"\b(?:only|must|requires?|needs?|may\s+not|cannot|unless|at\s+least|two|second|separate)\b", re.I)


def sentences(text):
    return [part for part in re.split(r"(?<=[.?!;])\s+", text) if part.strip()]


def read(text):
    """(True, False or None for "cannot tell", total or None, the reasons) for a question about releasing one order; None for any other question."""
    if not ASKS.search(text):
        return None
    told = [part for part in sentences(text) if not part.rstrip().endswith("?")]
    body, against, met = " ".join(told), [], []
    totals = {amount(found) for found in TOTAL.findall(body)}
    total = totals.pop() if len(totals) == 1 else None
    known = set()
    if (rule := ONLY.search(body)) and (state := STATE.search(body)):
        wanted, held = (rule[1] or rule[2]).lower(), state[1].lower()
        again = [part for part in told if AGAIN.search(part)]
        if wanted == held or any(not NONE.search(part) for part in again):
            met.append(f"its state is {wanted}")
        else:
            against.append(f"its state is {held}, and only {wanted} orders may be released")
        known |= {part for part in told if ONLY.search(part) or part in again}
    for part in told:
        cap = None if CENTRE.search(part) else APPROVED.search(part)
        if cap and total is not None and amount(cap[1]) != total:
            limit = amount(cap[1])
            (against if total > limit else met).append(f"the total of {money(total)} is {'over' if total > limit else 'within'} the {money(limit)} approved")
            known.add(part)
    centre = CENTRE.search(body)
    if centre:
        charges = [(amount(value), code.upper()) for value, code in CHARGE.findall(body)]
        away = [(value, code) for value, code in charges if code != centre[1].upper() and value > 0]
        excused = [part for part in told if EXCEPTION.search(part) and not RULE.search(part)]
        waiver = [part for part in told if re.search(r"\bexception\b.*\b(?:logged|recorded|granted|approved|on file)\b", part, re.I) and not NONE.search(part)]
        if charges and total is not None and sum(value for value, _ in charges) == total:
            if away and not waiver:
                against.append(f"{' and '.join(f'{money(value)} is charged to {code}' for value, code in away)} instead of {centre[1]}, without an exception")
            else:
                met.append(f"it is charged to {centre[1]}" if not away else f"the exception for {away[0][1]} is recorded")
            known |= {part for part in told if CENTRE.search(part) or EXCEPTION.search(part)} | set(excused)
    left = [part for part in told if RULE.search(part) and part not in known]
    if against:
        return False, total, against
    return (None, total, left) if left or not met else (True, total, met)


def answer(name, found, text=""):
    """(the sentence, whether the order may be released)."""
    may, total, reasons = found
    first = f" The total of the order is {money(total)}." if total is not None and SUM.search(text) else ""
    if may is None:
        why = f"this rule was not read: {reasons[0].strip()[:120]}" if reasons else "the question gives no rule that decides it"
        return f"Cannot tell whether {name} can be released: {why}.".replace("..", ".") + first, None
    return (f"Yes, {name} can be released: " if may else f"No, {name} cannot be released: ") + f"{'; '.join(reasons)}.{first}", may


