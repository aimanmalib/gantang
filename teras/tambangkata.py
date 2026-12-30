"""The words for a fare question that is decided by a schedule of days (teras/jadualfi.py), by a cancelled flight, or that asks for the rules of a bare code."""
import re

from teras import jadualfi

TOPICS = {   # what a question about a fare basis asks for, in the order of the answer
    "the baggage allowance": r"baggage|luggage|\bbags?\b",
    "the change fee": r"\bchang\w*|\brebook\w*",
    "the cancellation and refund rules": r"\bcancel\w*|\brefund\w*",
}


def shown(value, code):
    return f"{code} {value:,.2f}".strip()


def listed(words):
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else words[0]


def bare_code(question, code):
    """The answer about a fare basis code whose fare notes nobody gave."""
    asked = [topic for topic, form in TOPICS.items() if re.search(form, question, re.I)] or ["the fare rules"]
    return (f"{listed(asked).capitalize()} of fare basis {code} cannot be told from the code: it is a label, and the airline keeps its rules in the fare notes of the "
            "ticket. They are in the fare conditions of the booking confirmation, or the airline reads them out for the ticket number")


def by_schedule(text, today):
    """{"answer", "fee", "back", "cost", "currency", "kind", "when"} from a fee schedule and the day of the change or cancellation, or None."""
    kind, tiers = jadualfi.schedule(text)
    if not tiers:
        return None
    hours, said = jadualfi.ahead(text, today)
    tier = jadualfi.applies(tiers, hours) if hours is not None and hours >= 0 else None
    if tier is None:
        return None
    code = next((t.code for t in tiers if t.code), "") or (m[0].strip() if (m := re.search(r"[$€£]|\b(?:USD|EUR|GBP|AUD|CAD|SGD|MYR)\b", text)) else "")
    code = {"$": "USD", "€": "EUR", "£": "GBP"}.get(code, code)
    fare, new, more = (jadualfi.figure(form, text) for form in (jadualfi.FARE, jadualfi.NEW, jadualfi.MORE))
    part = tier.money if tier.money is not None else fare * tier.share / 100 if fare is not None else None
    price = shown(tier.money, code) if tier.money is not None else f"{tier.share.normalize():f}% of the fare"
    other = next((t for t in tiers if t is not tier), None)
    act = "change" if kind == "change" else "cancellation"
    when, said = said, said.split(" (")[0]   # the two dates go into the rules of the reply
    if tier.said.lower().startswith(("otherwise", "after", "there", "any", "later", "closer", "in all")):
        needs = shown(other.money, code) if other.money is not None else f"{other.share.normalize():f}% of the fare"
        why = f"the {act} is {said}, so {price} applies, not the {needs} for {other.said}"
    else:
        sets = f"a fee of {price}" if tier.fee else f"a refund of {price}"
        why = f"the {act} is {said}, and the rule for {tier.said.removesuffix(' before departure').removeprefix('from ')} sets {sets}"
    out = {"kind": kind, "when": when, "currency": code, "fee": part if tier.fee else None, "back": None, "cost": None, "fare": fare}
    if kind == "change":
        if part is None or not tier.fee:
            return None
        gap = more if more is not None else max(new - fare, 0) if new is not None and fare is not None else None
        if gap is None:
            due = " plus any fare difference" if re.search(r"fare\s+difference|difference\s+in\s+fare", text, re.I) else ""
            return out | {"answer": f"You pay {shown(part, code)}{due}: {why}"}
        extra = f"plus the {shown(gap, code)} fare difference" if gap else "and no fare difference"
        return out | {"cost": part + gap, "answer": f"You pay {shown(part + gap, code)}: the {shown(part, code)} change fee {extra}. {why[0].upper() + why[1:]}"}
    if part is None or fare is None and tier.fee:
        return out | {"answer": f"{price[0].upper() + price[1:]} {'is kept as the cancellation fee' if tier.fee else 'comes back'}: {why}"}
    back = max(fare - part, 0) if tier.fee else part
    return out | {"back": back, "fee": part if tier.fee else fare - part if fare is not None else None,
                  "answer": f"{shown(back, code)} comes back{f' of the {shown(fare, code)} fare' if fare is not None else ''}: {why}"}


def by_conditions(text, today):
    """(kept, answer) for an advance purchase or a length of stay, or None."""
    held = jadualfi.conditions(text, today)
    if not held:
        return None
    broken = [said for kept, said in held if not kept]
    if broken:
        return False, f"No, the fare rule is not met: {'; '.join(broken)}"
    return True, f"Yes, the fare rule is met: {'; '.join(said for _, said in held)}"
