"""Return window of a retailer as its own policy page states it (quoted, with the address and date read), and the last day to return for a purchase date."""
import datetime as dt
import re
from dataclasses import replace
from functools import cache

import yaml

from teras import arah, lalu, polisi, polisijam, pulangan, tarikh, tempoh
from teras.balasan import missing, reply
from teras.tetapan import ROOT

VERSION = "1.3.0"
METHOD = ("The retailer is found by its listed names. The return window is the one its own return-policy page states, quoted word for word with the page's "
          "address and the date it was read (config/peruncit.yaml). When the question names a kind of item the page gives a different window for "
          "(electronics, sale items, ...), that window is used. With a purchase or delivery date, the last day to return = "
          "that date + the window. Terms the question itself states are used as stated: the window for the kind of goods, the days used, the condition asked for, "
          "a time to report damage, and who pays.")
WHY_DISTINCT = "Quotes the retailer's own policy page word for word with its address and date, applies category exceptions, and counts the last return day."
EXAMPLE = "How many days does Walmart allow for returns?"
LAST_DAY = re.compile(r"\bdeadline\b|\b(?:last|final|latest)\s+(?:possible\s+)?(?:day|date)\b|\b(?:until|by|before)\s+when\b|\b(?:what|which)\s+(?:date|day)\b"
                      r"|\bwhen\b[^?]*\b(?:end|ends|close|closes|expires?|run\s+out|by|latest|last)\b", re.I)
SHOP = re.compile(r"\b(?i:at|from|to|by|does|will|with)\s+((?:[A-Z][\w'’&.-]*)(?:\s+(?:&\s+|of\s+)?[A-Z][\w'’&.-]*){0,3})"
                  r"|\b((?:[A-Z][\w&.-]*\s+){0,2}[A-Z][\w&.-]*['’]s?)\s+(?:return|refund)")
NO_SHOP = re.compile(r"(?:The\s+)?(?:US|USA|UK|U\.S\.|EU|United\s+(?:States|Kingdom)|Canada|Australia|Europe|What|How|When|My|I|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
                     r"|Christmas|Black\s+Friday)\b(?!\s+[A-Z])|(?i:" + tempoh.NAME + ")")
DAYS_LEFT = re.compile(r"\bhow\s+(?:many\s+(?:more\s+)?days|much\s+(?:more\s+)?time|long)\b[^?]{0,40}\b(?:left|remain\w*|still\s+have)\b", re.I)
OUTCOME = re.compile(r"\bcut-?\s?off\s+(?:date|day)\b|\b(?:last|final|latest)\s+(?:possible\s+)?(?:day|date)\b|\bcan\s+(?:it|this|I|we|they)\b[^.?]{0,30}\breturn", re.I)
PAID = re.compile(r"[$€£]\s?\d|\b(?:USD|EUR|GBP)\s?\d")
BACK = re.compile(r"\brefund\b|\bhow\s+much\b[^.?]{0,30}\bback\b", re.I)
HOW = re.compile(r"\W*(?:how|what|which|when|until)\b", re.I)


POLICY = re.compile(
    r"\b(\d{1,3})[- ]?(?:calendar )?(?:day|week)s?[- ](?:\w+[- ]){0,2}?(?:return|refund|exchange)s?\b(?! (?:ago|later))"
    r"|\b(\d{1,3})[- ](?:calendar[- ])?days?[- ]policy\b"
    r"|\b(?:returns?|refunds?|exchanges?|policy|window|returned)\b(?:(?!\bbought\b|\bpurchased?\b|[.?!;]).){0,50}?"
    r"\b(?:within|up to|for|is|of|allows?|under|:)\s+(\d{1,3})\s+(?:calendar )?(?:days?|weeks?)\b(?!\s+(?:ago|later|old))"
    r"|\b(?:shop|store|seller|retailer|merchant|they|company|website|policy)\s+(?:gives?|offers?|allows?|grants?|accepts?)\s+(?:me\s+|us\s+|customers\s+|buyers\s+)?"
    r"(\d{1,3})\s+(?:calendar )?(?:days?|weeks?)\b(?=\s+(?:from|after|to|for|since)\b|[.,;])", re.I)


@cache
def table():
    parts = [yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))["retailers"] for name in ("peruncit.yaml", "peruncit-2.yaml")]
    return parts[0] | parts[1]


def places(entry, text):
    """Every place where the text names this retailer; a name that is also an ordinary word (`proper`: Boots, Next, Gap) counts only as written."""
    for names, flags in ((entry["names"], re.I), (entry.get("proper", []), 0)):
        for name in names:
            yield from re.finditer(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, flags)


def found_retailer(text):
    """The listed retailer whose longest name appears in the text, or None."""
    hit = best_hit(text)
    return hit[3] if hit else None


def compared(ask):
    """The reply for a question that sets two or more held retailers against each other, or None."""
    if not pulangan.COMPARE.search(ask.question):
        return None
    text = ask.question.replace("’", "'")
    held = {key: entry for key, entry in table().items() if any(places(entry, text))}
    if len(held) < 2:
        return None
    names = [name for entry in held.values() for name in entry["names"]]
    rows, proofs, doubts = [], [], []
    for entry in held.values():
        special = pulangan.exception(entry, ask.question, names)
        used = special or entry
        free = not special and entry.get("unlimited")
        days = float("inf") if free else used["days"] or 0
        span = "no time limit" if free else f"{days} days" if days else "no returns or no window named"
        rows.append((days, entry["label"], span, special["what"] if special else "most items"))
        found, _, _, _, warned = standing(entry, {used["quote"]: used.get("url") if special else None})
        proofs += found
        doubts += warned
    rows.sort(key=lambda row: -row[0])
    lead = f"{rows[0][1]} gives the longest time" if rows[0][0] > rows[1][0] else f"{rows[0][1]} and {rows[1][1]} give the same time, the longest named"
    return reply(f"{lead}: " + "; ".join(f"{label} {span} ({what})" for _, label, span, what in rows) + ".", verdict="compared", method=METHOD,
                 confidence="partial" if doubts else "single", evidence=proofs, limitations=[*doubts, "Usual windows; holiday extensions are not compared."],
                 fields={"retailer": ", ".join(row[1] for row in rows), "return_window_days": None, "conditions": [], "verified": not doubts,
                         "sources": [entry["url"] for entry in held.values()]})


def best_hit(text):
    """(0 for a shop or 1 for what can be a brand, -length, position, key) of the retailer the text names, or None."""
    text = text.replace("’", "'")
    hits = []
    for key, entry in table().items():
        for m in places(entry, text):
            hits.append((pulangan.seller_rank(text, m.start(), m.end()), m.start() - m.end(), m.start(), key))
    return min(hits, default=None)


def which(ask):
    """(key of the retailer or None, name of a shop that is not held or ""). A brand in the question does not stand in for a shop that is not held."""
    given, hit = ask.get("retailer"), best_hit(ask.question)
    if given and (key := found_retailer(given)):
        return key, ""
    shop = given or shop_named(ask.question)
    if hit and (hit[0] == 0 or not shop):
        return hit[3], ""
    return None, shop


def shop_named(question):
    """A shop that the question names and the table does not hold ("bought at Best Buy", "Macy's return policy"), or ""."""
    names = [m[1] or (re.sub(r"['’]s?$", "", m[2]) if " " in m[2] else m[2]) for m in SHOP.finditer(question)]   # one word may own its 's: Macy's, Lowe's
    return next((name.rstrip(".'’") for name in names if not NO_SHOP.match(name)), "")


def evidence(entry, quote, read=None, url=None):
    url = url or entry["url"]
    source = f"return policy as quoted by {url.split('/')[2].removeprefix('www.')}" if entry.get("own_url") else "return policy page"
    return {"source": f"{entry['label']} {source}", "url": url, "retrieved_at": f"{read or entry['read']}T00:00:00Z", "quote": quote}


def standing(entry, quotes, holiday=None):
    """(evidence, confidence, verified, addresses, limits) of an entry: its own page, or two sites that quote it when that page refuses reading."""
    proofs = [evidence(entry, quote, url=url) for quote, url in quotes.items()]
    if holiday:
        proofs.append(evidence(entry, holiday["quote"], holiday.get("read"), holiday.get("url")))
    if not (own := entry.get("own_url")):
        return proofs, "single", True, [entry["url"]], []
    also = entry["also"]
    proofs.append(evidence(entry, also["quote"], url=also["url"]))
    return proofs, "partial", False, [entry["url"], also["url"]], [
        f"{entry['label']}'s own page ({own}) refused automated reading or sent no text; the figures are those two independent sites quote from it."]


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
    bought, asked = [day for _, day, *_ in tarikh.dates(ask.question, today)], pulangan.days_asked(past)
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
        used = asked
        window = {"days_used": used}
        lead, text = "Yes, " if used <= days else "No, ", f"{used} days is {'within' if used <= days else 'past'} the {days}-day return window"
    if not bought and not asked and OUTCOME.search(ask.question):
        text += ", but no purchase or delivery date is given, so the last day and whether it can still go back cannot be told. Count the days from that date"
        text += "" if PAID.search(ask.question) else "; the refund cannot be told either, because no price is given" if BACK.search(ask.question) else ""
    if bought and LAST_DAY.search(arah.asked(ask.question)) and not arah.STARTS.match(arah.asked(ask.question)):
        lead, text = "", f"The last day {'is' if last >= today else 'was'} {last.isoformat()}, counted from {bought[0].isoformat()}: the return window is {days} days"
    text = lead + text + "."
    return reply(text[0].upper() + text[1:], value=days, unit="days", method=METHOD, confidence="computed", fields=fields, window=window or None,
                 days_used=window.get("days_used"),
                 limitations=["The policy is taken as the question states it; it was not checked with the retailer."])


def from_terms(case, ask, who):
    """The reply for a question that states several windows, conditions or a fee, and the case they are for (teras/polisi.py)."""
    days, last = case.chosen.days if case.chosen else None, polisi.last_day(case)
    text = case.text + polisi.refund(ask.question, case)
    if last and LAST_DAY.search(arah.asked(ask.question)):
        text = f"The last day is {last.isoformat()}, {days} days after {case.dates['from'].isoformat()}. {text}"
    verdict = "unknown" if not case.chosen else {None: None, True: "allowed", False: "not_allowed"}[case.allowed]
    return reply(text, verdict=verdict, value=days, unit="days", method=METHOD,
                 confidence="unplaced" if not case.chosen else "partial" if case.notes else "computed",
                 fields={"retailer": who, "return_window_days": days, "conditions": [], "verified": False, "sources": ["policy stated in the question"]},
                 window=(case.dates | {"last_day": last}) if last else None, days_used=case.used, fee=case.cost or None,
                 limitations=[*case.notes, "The terms are taken as the question states them; they were not checked with the retailer."])


def in_hours(told, ask):
    """The reply for a deadline in hours that the question states (teras/polisijam.py)."""
    return reply(told.text, verdict={None: "unknown", True: "allowed", False: "not_allowed"}[told.allowed], value=told.hours, unit="hours", method=METHOD,
                 confidence="unplaced" if told.allowed is None else "partial" if told.notes else "computed",
                 fields={"retailer": ask.get("retailer") or None, "return_window_days": round(told.hours / 24, 2), "conditions": [], "verified": False,
                         "sources": ["policy stated in the question"]}, hours_used=told.used, last_moment=told.until and told.until.isoformat(timespec="minutes"),
                 limitations=[*told.notes, "The terms are taken as the question states them; they were not checked with the retailer."])


def by_terms(ask, own, today):
    """The case under the terms of the question, when it holds more than one plain window that `from_policy` answers."""
    case = polisi.read(ask.question, today, ask.get("retailer"))
    if not case or own is None:
        return case
    dated = [day for _, day in tarikh.dates(ask.question, today)]
    simple = (case.dates.get("from") == dated[0] and case.dates.get("returned", today) in (today, *dated[1:2]) if dated
              else pulangan.days_asked(POLICY.sub(" ", ask.question)) == case.used)
    refused = case.allowed is False and case.used <= case.chosen.days
    return case if len(case.windows) > 1 or refused or case.notes or not simple or polisi.refund(ask.question, case) else None


async def answer(ask, client):
    ask = replace(ask, question=lalu.plain_dates(ask.question))   # 12/01/2026
    if both := compared(ask):
        return both
    if told := polisijam.read(ask.question, client.now().date()):
        return in_hours(told, ask)
    key, shop = which(ask)
    own = stated(ask.question)
    if case := by_terms(ask, own, client.now().date()):
        return from_terms(case, ask, table()[key]["label"] if key else ask.get("retailer") or None)
    if own:
        return from_policy(own, ask, client.now().date(), table()[key]["label"] if key else ask.get("retailer") or None)
    if key is None:
        if not shop:
            return missing(["the retailer"], EXAMPLE, METHOD)
        return reply(f"No return policy of {shop} is held here, so no window{' and no last day' if LAST_DAY.search(ask.question) else ''} "
                     "is given.", verdict="not_listed", method=METHOD,
                     confidence="none", fields={"retailer": shop, "return_window_days": None, "conditions": [], "verified": False, "sources": []},
                     listed=sorted(entry["label"] for entry in table().values()),
                     limitations=[f"Only the {len(table())} retailers whose policy is held here are answered; none is guessed. Held: "
                                  + ", ".join(sorted((entry["label"] for entry in table().values()), key=str.lower)) + "."])
    entry = table()[key]
    special = pulangan.exception(entry, ask.question, entry["names"])
    days, quote, what = (special["days"], special["quote"], special["what"]) if special else (entry["days"], entry["quote"], "most items")
    if special and special.get("member"):
        what = f"most items by {what}"
    today = client.now().date()
    bought = [day for _, day in tarikh.dates(ask.question, today)]
    if not bought and entry.get("holiday") and (day := pulangan.bought_ago(ask.question, today)):
        bought = [day]
    usual = bought[0] + dt.timedelta(days=days - bool(entry.get("purchase_day_counts"))) if bought and days is not None else None
    holiday = pulangan.season(entry, ask.question, bought[0], usual) if usual else None
    proofs, sure, verified, addresses, warned = standing(entry, {entry["quote"]: None} | ({quote: special.get("url")} if special else {}), holiday)
    fields = {"retailer": entry["label"], "return_window_days": days, "conditions": entry["conditions"], "verified": verified, "sources": addresses}
    notes = [*warned, *([entry["note"]] if entry.get("note") else []), *pulangan.other_windows(entry, special)]
    if days is None:
        unlimited = not special and entry.get("unlimited")
        sentence = (f"{entry['label']} sets no time limit for returns of {what}." if unlimited
                    else f"{entry['label']} does not take returns of {what}, or gives no window for them.")
        return reply(sentence, verdict="no_time_limit" if unlimited else "no_window", method=METHOD, confidence=sure, fields=fields,
                     country=entry["country"], category=what, fee=entry["fee"], evidence=proofs,
                     limitations=[*notes, f"As the page read on {entry['read']} states it; the retailer can change it."])
    sentence = f"{entry['label']} allows {days} days for returns of {what}{entry.get('then', '') if not special else ''}."
    window = {}
    asked = pulangan.days_asked(ask.question)
    lead = ""
    if bought:
        start, last = bought[0], holiday["until"] if holiday else usual
        window = {"from": start, "last_day": last, "days_left": (last - today).days} | ({"holiday_extension": True, "usual_last_day": usual} if holiday else {})
        back = next((day for day in bought[1:] if day > start), None)   # a return day the question gives; without one the day is today
        told = f" ({window['days_left']} days from today)." if last >= today else f", {(today - last).days} days ago."
        since = f"From {start.isoformat()}, the last day is {last.isoformat()}" + (" (the first day counts)" if entry.get("purchase_day_counts") else "")
        if holiday:
            since = f"{pulangan.told(entry, holiday)}, so for {start.isoformat()} the last day is {last.isoformat()}"
        if by_day := LAST_DAY.search(arah.asked(ask.question)):
            sentence = (f"The last day is {last.isoformat()}: {pulangan.told(entry, holiday)}. The usual window of {days} days ends on {usual.isoformat()}." if holiday
                        else f"The last day is {last.isoformat()}, counted from {start.isoformat()}: {sentence}")
        elif DAYS_LEFT.search(ask.question) and last >= today:
            sentence = f"{window['days_left']} days are left: {since[0].lower() + since[1:] if not holiday else since}. {sentence}"
        elif back:
            sentence += f" {since}; {back.isoformat()} is {'within' if back <= last else 'after'} it."
        else:
            sentence += f" {since}{told}"
        if not by_day and re.search(r"\b(?:can|could|may|still|eligible|allowed|returnable)\b", ask.question, re.I) and not HOW.match(arah.asked(ask.question)):
            lead = "Yes, " if last >= (back or today) else "No, "
    elif asked:
        count = asked
        window = {"days_asked": count}
        lead = "Yes, " if count <= days else "No, "
        sentence += f" {count} days is {'within' if count <= days else 'past'} it."
    sentence = lead + sentence
    return reply(sentence, value=days, unit="days", method=METHOD, confidence=sure, fields=fields, country=entry["country"], category=what,
                 fee=entry["fee"], window=window or None, evidence=proofs,
                 limitations=[*notes, f"As the page read on {entry['read']} states it for {entry['country']}; holiday extensions, member programmes and other "
                              "countries' stores can differ.",
                              "The day of purchase or receipt counts as day 1, as the page says." if entry.get("purchase_day_counts")
                              else "Counted from the date given; the retailer may count from delivery."])
