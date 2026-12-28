"""Return window of a retailer as its own policy page states it (quoted, with the address and date read), and the last day to return for a purchase date."""
import datetime as dt
import re
from dataclasses import replace
from functools import cache

import yaml

from teras import arah, lalu, tarikh, tempoh
from teras.balasan import missing, reply
from teras.tetapan import ROOT

VERSION = "1.1.2"
METHOD = ("The retailer is found by its listed names. The return window is the one its own return-policy page states, quoted word for word with the page's "
          "address and the date it was read (config/peruncit.yaml). When the question names a kind of item the page gives a different window for "
          "(electronics, sale items, ...), that window is used. With a purchase or delivery date, the last day to return = "
          "that date + the window. A window the question itself states (\"returns within 30 days\") is used as stated.")
WHY_DISTINCT = "Quotes the retailer's own policy page word for word with its address and date, applies category exceptions, and counts the last return day."
EXAMPLE = "How many days does Walmart allow for returns?"
LAST_DAY = re.compile(r"\b(?:last|final|latest)\s+(?:possible\s+)?(?:day|date)\b|\b(?:until|by|before)\s+when\b|\b(?:what|which)\s+(?:date|day)\b"
                      r"|\bwhen\b[^?]*\b(?:end|ends|close|closes|expires?|run\s+out|by|latest|last)\b", re.I)
SHOP = re.compile(r"\b(?i:at|from|to|by|does|will|with)\s+((?:[A-Z][\w'’&.-]*)(?:\s+(?:&\s+|of\s+)?[A-Z][\w'’&.-]*){0,3})"
                  r"|\b((?:[A-Z][\w&.-]*\s+){0,2}[A-Z][\w&.-]*['’]s?)\s+(?:return|refund)")
NO_SHOP = re.compile(r"(?:The\s+)?(?:US|USA|UK|U\.S\.|EU|United\s+(?:States|Kingdom)|Canada|Australia|Europe|What|How|When|My|I|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
                     r"|Christmas|Black\s+Friday)\b(?!\s+[A-Z])|(?i:" + tempoh.NAME + ")")
AFTER = re.compile(r"\b(?:after|within|in|at|past)\s+(\d{1,4})\s+days?\b|\b(\d{1,4})\s+days?\s+(?:after|later|since|ago|old|past)\b", re.I)


POLICY = re.compile(
    r"\b(\d{1,3})[- ]?(?:calendar )?(?:day|week)s?[- ](?:\w+[- ]){0,2}?(?:return|refund|exchange)s?\b(?! (?:ago|later))"
    r"|\b(\d{1,3})[- ](?:calendar[- ])?days?[- ]policy\b"
    r"|\b(?:returns?|refunds?|exchanges?|policy|window|returned)\b(?:(?!\bbought\b|\bpurchased?\b|[.?!;]).){0,50}?"
    r"\b(?:within|up to|for|is|of|allows?|under|:)\s+(\d{1,3})\s+(?:calendar )?(?:days?|weeks?)\b(?!\s+(?:ago|later|old))", re.I)


@cache
def table():
    return yaml.safe_load((ROOT / "config" / "peruncit.yaml").read_text(encoding="utf-8"))["retailers"]


def found_retailer(text):
    """The listed retailer whose longest name appears in the text, or None."""
    hits = []
    for key, entry in table().items():
        for name in entry["names"]:
            if m := re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.I):
                hits.append((-len(name), m.start(), key))
    return min(hits)[2] if hits else None


def shop_named(question):
    """A shop that the question names and the table does not hold ("bought at Best Buy", "Macy's return policy"), or ""."""
    names = [m[1] or (re.sub(r"['’]s?$", "", m[2]) if " " in m[2] else m[2]) for m in SHOP.finditer(question)]   # one word may own its 's: Macy's, Lowe's
    return next((name.rstrip(".'’") for name in names if not NO_SHOP.match(name)), "")


def evidence(entry, quote):
    return {"source": f"{entry['label']} return policy page", "url": entry["url"], "retrieved_at": f"{entry['read']}T00:00:00Z", "quote": quote}


def stated(question):
    """The return window in days that the question itself gives as the policy, or None."""
    found = POLICY.search(question)
    if not found:
        return None
    count = next(group for group in found.groups() if group)
    return int(count) * (7 if re.search(r"week", found.group(), re.I) else 1)


def from_policy(days, ask, today, who):
    """The reply for a question that states the policy: is the return in time, and which day is the last."""
    past = POLICY.sub(" ", ask.question)
    bought, asked = [day for _, day, *_ in tarikh.dates(ask.question, today)], AFTER.search(past)
    fields = {"retailer": who, "return_window_days": days, "conditions": [], "verified": False, "sources": ["policy stated in the question"]}
    window, lead = {}, ""
    text = f"the return window is {days} days"
    if bought:
        last, back = bought[0] + dt.timedelta(days=days), bought[1] if len(bought) > 1 else today
        used = (back - bought[0]).days
        window = {"from": bought[0], "last_day": last, "returned": back, "days_used": used}
        lead = "Yes, " if used <= days else "No, "
        text = f"{used} days have passed and {text}, so the last day {'is' if back <= last else 'was'} {last.isoformat()}"
    elif asked:
        used = int(asked[1] or asked[2])
        window = {"days_used": used}
        lead, text = "Yes, " if used <= days else "No, ", f"{used} days is {'within' if used <= days else 'past'} the {days}-day return window"
    text = lead + text + "."
    return reply(text[0].upper() + text[1:], value=days, unit="days", method=METHOD, confidence="computed", fields=fields, window=window or None,
                 days_used=window.get("days_used"),
                 limitations=["The policy is taken as the question states it; it was not checked with the retailer."])


async def answer(ask, client):
    ask = replace(ask, question=lalu.plain_dates(ask.question))   # 12/01/2026
    text = " ".join(part for part in (ask.get("retailer"), ask.question) if part)
    key = found_retailer(text)
    if own := stated(ask.question):
        return from_policy(own, ask, client.now().date(), table()[key]["label"] if key else ask.get("retailer") or None)
    if key is None:
        shop = ask.get("retailer") or shop_named(ask.question)
        if not shop:
            return missing(["the retailer"], EXAMPLE, METHOD)
        return reply(f"No return policy of {shop} is held here, so no window{' and no last day' if LAST_DAY.search(ask.question) else ''} "
                     "is given.", verdict="not_listed", method=METHOD,
                     confidence="none", fields={"retailer": shop, "return_window_days": None, "conditions": [], "verified": False, "sources": []},
                     listed=sorted(entry["label"] for entry in table().values()),
                     limitations=["Only the 40 retailers whose own policy pages were read are answered; none is guessed."])
    entry = table()[key]
    rest = re.sub("|".join(re.escape(name) for name in entry["names"]), " ", ask.question, flags=re.I)
    special = next((item for item in entry["exceptions"] if re.search(rf"(?<![\w-])(?:{item['words']})(?![\w-])", rest, re.I)), None)
    days, quote, what = (special["days"], special["quote"], special["what"]) if special else (entry["days"], entry["quote"], "most items")
    proofs = [evidence(entry, entry["quote"])] + ([evidence(entry, special["quote"])] if special else [])
    fields = {"retailer": entry["label"], "return_window_days": days, "conditions": entry["conditions"], "verified": True, "sources": [entry["url"]]}
    notes = [entry["note"]] if entry.get("note") else []
    if days is None:
        unlimited = not special and entry.get("unlimited")
        sentence = (f"{entry['label']} sets no time limit for returns of {what}." if unlimited
                    else f"{entry['label']} does not take returns of {what}, or gives no window for them.")
        return reply(sentence, verdict="no_time_limit" if unlimited else "no_window", method=METHOD, confidence="single", fields=fields,
                     country=entry["country"], category=what, fee=entry["fee"], evidence=proofs,
                     limitations=[*notes, f"As the page read on {entry['read']} states it; the retailer can change it."])
    sentence = f"{entry['label']} allows {days} days for returns of {what}."
    window = {}
    today = client.now().date()
    bought = tarikh.dates(ask.question, today)
    asked = AFTER.search(rest)
    lead = ""
    if bought:
        start = bought[0][1]
        last = start + dt.timedelta(days=days)
        window = {"from": start, "last_day": last, "days_left": (last - today).days}
        back = next((day for _, day in bought[1:] if day > start), None)   # a return day the question gives; without one the day is today
        told = f" ({window['days_left']} days from today)." if last >= today else f", {(today - last).days} days ago."
        if by_day := LAST_DAY.search(arah.asked(ask.question)):
            sentence = f"The last day is {last.isoformat()}, counted from {start.isoformat()}: {sentence}"
        elif back:
            sentence += f" From {start.isoformat()}, the last day is {last.isoformat()}; {back.isoformat()} is {'within' if back <= last else 'after'} it."
        else:
            sentence += f" From {start.isoformat()}, the last day is {last.isoformat()}{told}"
        if not by_day and re.search(r"\b(?:can|could|may|still|eligible|allowed)\b", ask.question, re.I):
            lead = "Yes, " if last >= (back or today) else "No, "
    elif asked:
        count = int(asked[1] or asked[2])
        window = {"days_asked": count}
        lead = "Yes, " if count <= days else "No, "
        sentence += f" {count} days is {'within' if count <= days else 'past'} it."
    sentence = lead + sentence
    return reply(sentence, value=days, unit="days", method=METHOD, confidence="single", fields=fields, country=entry["country"], category=what,
                 fee=entry["fee"], window=window or None, evidence=proofs,
                 limitations=[*notes, f"As the page read on {entry['read']} states it for {entry['country']}; holiday extensions, member programmes and other "
                              "countries' stores can differ.", "Counted from the date given; the retailer may count from delivery."])
