"""Fare rules: refundable or not, fees, and what the US 24-hour and refund rules give on top of the ticket's own conditions."""

import re

from teras import arah, hadbatal, kreditambang, tambang, tambangkata, tariftampal
from teras.balasan import missing, reply
from teras.klien import stamp
from teras.soalan import sentences

VERSION = "1.2.0"
METHOD = (
    "The conditions written in the question are read: refundable or not, change and cancellation fees, fare. On top of them two US rules are applied: 14 CFR "
    "259.5(b)(4), a booking "
    "made at least 7 days before departure can be cancelled without penalty (or held unpaid) for 24 hours; and 14 CFR part 260, a refund is due when "
    "the airline cancels or significantly changes the flight and the passenger does not travel. Refund = fare − fee; cost of a change = fee + fare difference. "
    "A fee schedule by days before departure, an advance purchase and a minimum or maximum stay are applied to the dates in the question, and a deadline "
    "in hours to its two times, each on its own clock. "
    "A flight that the airline cancelled is also refunded under article 8 of Regulation (EC) 261/2004 when it leaves from the European Union. "
    "When only a fare name is given, the usual meaning of that name is stated as such."
)
WHY_DISTINCT = "Combines the ticket's own conditions with the US 24-hour rule and refund rule, computes what is left after the fee, and says which rule decided."
EXAMPLE = "Non-refundable fare of $420 with a $150 change fee, booked 10 hours ago on a US airline, departing in 30 days. Can I cancel for a full refund?"


def day_rule(found, rule):
    """True when the 24-hour rule applies, False when it does not, None when booking or departure time is missing."""
    if found["since"] is not None and found["since"] > rule["free_cancel_hours"] or found["until"] is not None and found["until"] < rule["free_cancel_days"]:
        return False
    return True if found["since"] is not None and found["until"] is not None else None


def no_help(found, rule):
    if found["since"] is not None and found["since"] > rule["free_cancel_hours"]:
        return f"The US 24-hour rule does not help, because {found['since_said'] or f'{found['since']:g} hours have passed since booking'}."
    return (f"The US 24-hour rule does not help, because {found['until_said'] or f'departure is {found['until']:g} days away'} and it needs at least "
            f"{rule['free_cancel_days']}.")


def money(value, currency):
    return f"{currency or ''} {value:,.2f}".strip()


def decide(found, rule):
    """(refundable, sentence, rule for the confidence, regulation used or None)."""
    limit = rule["change_international_h"] if found.get("international") else rule["change_domestic_h"]
    airline = (
        f"the airline {'cancels' if found.get('supposed') else 'cancelled'} the flight"
        if found["cancelled"]
        else f"the airline moved the flight by {found['moved_h']:g} hours (the limit is {rule['change_domestic_h']} hours for domestic and "
        f"{rule['change_international_h']} for international flights)"
        if found["moved_h"] and found["moved_h"] >= limit
        else None
    )
    where = "" if found["us"] else ", provided that the flight is to, from or within the United States"
    sure = "single" if found["us"] else "partial"
    unclear = found["moved_h"] and rule["change_domestic_h"] <= found["moved_h"] < rule["change_international_h"] and not found["international"]
    if airline and unclear and not tambang.DOMESTIC.search(found["text"]):
        return (
            None,
            f"It depends on the route: {airline}. On a domestic US itinerary a full refund is due if you do not travel (14 CFR part 260); "
            "on an international one it is not.",
            "partial",
            "refund_url",
        )
    if airline and found["cancelled"] and not found["us"]:
        return (
            True,
            f"Yes, the airline must refund the full fare: {airline.replace('the airline', 'it')}, and a passenger who declines another flight gets the money back "
            f"even on a non-refundable ticket "
            "(United States: 14 CFR part 260, for flights to, from or within the country; European Union: article 8 of Regulation (EC) 261/2004, for flights that "
            "leave from it).",
            sure,
            "refund_url",
        )
    if airline:
        return (
            True,
            f"Yes, a full refund is due{where}: {airline}, and US rules (14 CFR part 260) then give a refund even on a non-refundable ticket if you do not travel or "
            f"accept another flight.",
            sure,
            "refund_url",
        )
    if found["moved_h"] and found["refundable"] is False:
        return (
            False,
            f"No, a refund is not due by right: the airline moved the flight by {found['moved_h']:g} hours, and US rules (14 CFR part 260) give one from {limit} hours "
            f"on {'an international' if found.get('international') else 'a domestic'} itinerary; the fare itself is non-refundable.",
            sure,
            "refund_url",
        )
    applies = day_rule(found, rule)
    if applies and found["refundable"] is not True:
        return (
            True,
            (
                f"Yes, it can be cancelled for a full refund{where}: {found['since_said'] or f'it was booked {found['since']:g} hours ago'}, inside the 24-hour window, "
                f"and {found['until_said'] or f'departure is {found['until']:g} days away'} "
                f"(at least {rule['free_cancel_days']} are needed). This US rule (14 CFR 259.5) applies even to a non-refundable fare."
            ),
            sure,
            "rule_url",
        )
    if found["refundable"] is not None:
        why = "the conditions say so"
        text = f"{'Yes, the fare is ' + ('partly ' if found['partly'] else '') + 'refundable' if found['refundable'] else 'No, the fare is non-refundable'}: {why}."
        if applies is False and not found["refundable"]:
            text += " " + no_help(found, rule)
        recent = found["since"] is not None and found["since"] <= rule["free_cancel_hours"]
        if applies is None and not found["refundable"] and (recent or tambang.YESTERDAY.search(found["text"])):
            text += (
                f" If fewer than {rule['free_cancel_hours']} hours have passed since the booking and departure was at least "
                f"{rule['free_cancel_days']} days away then, a flight to, from or "
                "within the United States can still be cancelled for a full refund (14 CFR 259.5)."
            )
            return False, text, "partial", "rule_url"
        return found["refundable"], text, "computed", None
    if found["usual"]:
        name, kind = found["usual"]
        return (
            kind,
            f'{"Usually yes" if kind else "Usually no"}: fares sold as "{name}" are normally {"refundable" if kind else "not refundable"}. The airline\'s own '
            f"conditions decide, and they were not given.",
            "partial",
            None,
        )
    if applies is False:
        return None, f"Not by right: {no_help(found, rule)[0].lower()}{no_help(found, rule)[1:]} The fare's own conditions decide, and none was given.", "partial", None
    return None, "It cannot be told whether the fare is refundable: the question gives no refund condition.", "partial", None


def from_rule(ask, today, found):
    """The reply when a schedule of days, an advance purchase, a length of stay or a bare fare code decides the question; None when none of them does."""
    basis, taken = tambang.BASIS.search(ask.question), "The rules are taken as the question states them; the airline's published conditions are not looked up."
    if found["cancelled"] or found["moved_h"]:
        return None
    if deadline := hadbatal.read(ask.question, today):
        return reply(hadbatal.written(deadline), method=METHOD, confidence="computed", verdict="refundable" if deadline.kept else "non_refundable",
                     fields={"fare": ask.get("fare") or "the fare in the question", "refundable": deadline.kept, "change_fee": None,
                             "rules": [f"cancel {'more than' if deadline.strict else 'at least'} {deadline.asked} hours before departure"]},
                     hours_before_departure=float(round(deadline.before, 2)), limitations=[taken])
    if held := tambangkata.by_schedule(ask.question, today):
        change = held["kind"] == "change"
        back = None if change or held["fee"] is None or held["fare"] is None else held["fee"] < held["fare"]
        return reply(f"{held['answer']}.", method=METHOD, confidence="computed", verdict={True: "refundable", False: "non_refundable", None: "unknown"}[back],
                     fields={"fare": ask.get("fare") or "the fare in the question", "refundable": back, "change_fee": held["fee"] if change else None,
                             "rules": [f"{held['kind']} fee by days before departure: {held['when']}"]},
                     currency=held["currency"] or None, fare_amount=held["fare"], refund_amount=held["back"], change_cost=held["cost"],
                     cancellation_fee=None if change else held["fee"], limitations=[taken])
    if kept := tambangkata.by_conditions(ask.question, today):
        return reply(f"{kept[1]}.", method=METHOD, confidence="computed", verdict="fare_rule_met" if kept[0] else "fare_rule_broken",
                     fields={"fare": ask.get("fare") or "the fare in the question", "refundable": None, "change_fee": None, "rules": [kept[1]]}, limitations=[taken])
    if basis and found["refundable"] is None and not found["amounts"] and found["since"] is None and not found["usual"]:
        code = basis[1].upper()
        return reply(f"{tambangkata.bare_code(ask.question, code)}.", method=METHOD, confidence="partial", verdict="unknown",
                     fields={"fare": ask.get("fare") or code, "refundable": None, "change_fee": None, "rules": []},
                     limitations=["Fare notes are filed by the airlines and are not public; nothing is guessed from the letters of a code."])
    return None


async def answer(ask, client):
    rule = ask.options
    text = ". ".join(part for part in (ask.get("fare"), ask.question) if part)
    found = tambang.understand(text, client.now().date(), rule)
    if tariff := tariftampal.read(ask.question):
        return tariftampal.replied(tariff, METHOD, ask.get("fare"))
    if settled := from_rule(ask, client.now().date(), found):
        return settled
    if not found["cancelled"] and not found["moved_h"] and found["since"] is None and (credit := kreditambang.read(ask.question)):
        return reply(credit.text, verdict="non_refundable", method=METHOD, confidence="computed",
                     fields={"fare": ask.get("fare") or "the fare in the question", "refundable": False, "change_fee": None,
                             "rules": ["non-refundable", "a cancellation gives a travel credit less the fee"]},
                     currency=credit.currency, fare_amount=credit.fare, cancellation_fee=credit.fee, credit_amount=credit.credit,
                     limitations=["The rules are taken as the question states them; the airline's published conditions are not looked up."])
    found["international"] = bool(tambang.NOTICED.search(text))
    amounts, currency = found["amounts"], found["currency"]
    if "cancel_fee" not in amounts and "fare" in amounts and (share := tambang.penalty_share(text)) is not None:
        amounts["cancel_fee"] = amounts["fare"] * share / 100
    gone = "no_show_fee" in amounts and tambang.NO_SHOW.search(text)
    if gone:  # after a no-show the penalty for cancelling before departure no longer applies
        amounts["cancel_fee"] = amounts["no_show_fee"]
    basis = tambang.BASIS.search(text)
    fee = 0 if tambang.FREE_CHANGE.search(text) else amounts.get("change_fee")
    fixed = bool(tambang.NO_CHANGE.search(text))
    if (
        found["refundable"] is None
        and fee is None
        and not fixed
        and not found["usual"]
        and not basis
        and not (amounts and "cancel_fee" in amounts)
        and found["since"] is None
        and not found["cancelled"]
        and not found["moved_h"]
    ):
        return missing(["the fare's conditions (refundable or not, change fee), or when it was booked and when it departs"], EXAMPLE, METHOD)
    if found["refundable"] is None and amounts.get("cancel_fee") is not None:
        found["refundable"], found["partly"] = True, amounts["cancel_fee"] > 0
    refundable, sentence, confidence, regulation = decide(found, rule)
    rules, extra, left, change = [], [], None, None
    fare, cancel = amounts.get("fare"), amounts.get("cancel_fee")
    if refundable and not regulation and fare is not None and cancel is not None:
        left = max(fare - cancel, 0)
        extra.append(f"Refund after the {'no-show' if gone else 'cancellation'} fee: {money(fare, currency)} − {money(cancel, currency)} = {money(left, currency)}")
    if fixed:
        extra.append("No changes are permitted under these conditions")
    elif fee is not None:
        difference = amounts.get("difference", max(amounts["new_fare"] - fare, 0) if "new_fare" in amounts and fare is not None else None)
        change = fee + difference if difference is not None else None
        extra.append(
            "There is no change fee; a fare difference may still be due"
            if fee == 0 and difference is None
            else f"Change fee: {money(fee, currency)}"
            + (
                f"; with the fare difference of {money(difference, currency)} a change costs {money(change, currency)}"
                if difference is not None
                else ", plus any fare difference"
            )
        )
    if change is not None and fee and asks_change(ask.question) and TOTAL.search(arah.asked(ask.question)) and not regulation:
        extra.pop()
        sentence = f"The change costs {money(change, currency)} in total: the change fee of {money(fee, currency)} plus the fare difference of {money(difference, currency)}."
    elif asks_change(ask.question) and extra and not regulation:
        sentence = f"{extra.pop()}. {sentence}"
    if lead := figure_first(arah.asked(ask.question), refundable, regulation, left, fare, cancel, currency):
        sentence = f"{lead}. {arah.plain_lead(sentence)}"
    if basis:
        extra.append(
            f"The fare basis code {basis.group(1).upper()} is a label; its rules are in the airline's fare notes, which are not public, so nothing is read from the code"
        )
        confidence = "partial"
    if found["loose"]:
        extra.append("Amounts without a clear label, not used: " + ", ".join(money(value, currency) for value in found["loose"][:4]))
        confidence = "partial"
    if found["refundable"] is not None:
        rules.append("refundable" if found["refundable"] else "non-refundable")
    rules += ["changes not permitted"] if fixed else [f"change fee {money(fee, currency)}"] if fee is not None else []
    rules += [f"cancellation fee {money(cancel, currency)}"] if cancel is not None else []
    applies = day_rule(found, rule)
    rules += ["US 24-hour rule applies" if applies else "US 24-hour rule does not apply"] if applies is not None else []
    evidence = (
        [
            {
                "source": "14 CFR part 260 (US DOT)" if regulation == "refund_url" else "14 CFR 259.5(b)(4) (US DOT)",
                "url": rule[regulation],
                "retrieved_at": stamp(client.now()),
                "note": "rule kept in the configuration; not read again for this answer",
            }
        ]
        if regulation
        else []
    )
    subject = tambang.SUBJECT.search(ask.get("fare") or ask.question)
    return reply(
        " ".join([sentence, *(f"{part}." for part in extra)]),
        verdict={True: "refundable", False: "non_refundable", None: "unknown"}[refundable],
        method=METHOD,
        confidence=confidence,
        fields={
            "fare": ask.get("fare") or (basis.group(1).upper() if basis else subject.group().strip() if subject else "the fare in the question"),
            "refundable": refundable,
            "change_fee": fee,
            "rules": rules,
        },
        currency=currency,
        fare_amount=fare,
        refund_amount=left,
        change_cost=change,
        cancellation_fee=cancel,
        hours_since_booking=found["since"],
        days_to_departure=found["until"],
        evidence=evidence,
        limitations=[
            "The airline's published conditions are not looked up; the answer rests on what the question states.",
            "The 24-hour rule lets an airline offer a free 24-hour hold instead of free cancellation; a few do.",
            "Tickets bought through a travel agency can have the agency's own rules.",
        ],
    )


TOTAL = re.compile(r"\b(?:total|altogether|in\s+all)\b", re.I)
BACK = re.compile(r"\bhow\s+much\b[^?]*\b(?:back|refund\w*|returned)\b|\bwhat\s+(?:is|will\s+be|would\s+be|amount\s+is)\s+(?:refunded|the\s+refund)\b", re.I)
FEE = re.compile(r"\b(?:how\s+much|what)\s+(?:is|are|would|will)\s+(?:be\s+)?(?:the|my)\s+(?:cancel\w*|refund)\s+(?:fee|penalty|charge)\b", re.I)


def figure_first(asked, refundable, regulation, left, fare, cancel, currency):
    """The amount that a "how much" question asks for, or "": what comes back, or the cancellation fee."""
    if FEE.search(asked) and cancel is not None:
        return f"The cancellation fee is {money(cancel, currency)}"
    if not BACK.search(asked):
        return ""
    if refundable and regulation and fare is not None:
        return f"{money(fare, currency)}, the whole fare, comes back"
    return f"{money(left, currency)} comes back" if left is not None else ""


def asks_change(question):
    """A question about changing: its last question sentence does not ask for money back, and changing is mentioned."""
    last = next((question[a:b] for a, b in reversed(sentences(question)) if question[a:b].rstrip().endswith("?")), question)
    return bool(re.search(r"\bchang\w+", question, re.I)) and not re.search(r"refund|cancel|\bback\b", last, re.I)
