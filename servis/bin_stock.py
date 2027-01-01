"""Warehouse stock: units on hand from the counts and movements given, what is free to sell, and whether to reorder."""

import re
from decimal import ROUND_CEILING, Decimal

from teras import arah, daripadastok, kuarantin, stok, stokkumpulan, stokpek
from teras.balasan import missing, reply
from teras.tarikh import dates

VERSION = "1.2.0"
METHOD = (
    "Every number in the question takes the label of its own clause; a case or pallet count is multiplied out. On hand = stated stock (a physical count wins over the system "
    "figure) + received + returned − shipped. Available = on hand − allocated − damaged. Stock position = available + on order. Reorder when the position is "
    "at or below the reorder point; without one, reorder point = daily demand × lead time + safety stock. Several warehouses are given apart and added. "
    "Units in two groups are taken off once, returns count when they pass inspection, and a count is set beside postings still open."
)
WHY_DISTINCT = "Works out on hand, available and stock position step by step and shows the sum, instead of repeating the first number in the record."
COVER = re.compile(r"\bdays\s+(?:of|worth)\b|\bhow\s+(?:long|many\s+days)\b|\bcover\b", re.I)
SHORTAGE = re.compile(r"\b(?:free|available)\b[^.?!]{0,40}\b(?:shortage|shortfall)\b", re.I)
ASKS = (  # what the question sentence wants to know first, tried in this order
    ("order", re.compile(r"\bhow\s+(?:many|much)\b(?:(?!\band\b)[^?]){0,60}?\b(?:re-?order|should\s+(?:we|i)\s+(?:order|buy))\b", re.I)),
    ("reorder", re.compile(r"\b(?:re-?order(?!\s+(?:point|level))|replenish|order\s+more|(?:place|raise)\s+an?\s+order)\b", re.I)),
    ("count", re.compile(r"\b(?:discrepanc\w+|variance|difference|gap|(?:count|system)\b[^?]*\b(?:match|agree|differ)\w*)\b", re.I)),
    ("needed", re.compile(r"\b(?:fill|fulfil+|supply|cover|ship|enough|sufficient)\b", re.I)),
    ("available", re.compile(r"\b(?:how\s+(?:many|much)|what(?:\s+is|['’]s))\b(?![^?]*\bon[- ]hand\b)[^?]*"
                             r"\b(?:available|usable|sellable|free|left\s+to\s+(?:sell|promise)|(?:can|could)\s+(?:we|i)\s+(?:still\s+)?(?:sell|promise))\b", re.I)),
)
EXAMPLE = "SKU AB-1042 in Warehouse 3: 500 units on hand, 120 allocated, 200 on order, reorder point 400. How many are available and should we reorder?"
SHOWN = {"received": "+ {} received", "returned": "+ {} returned", "shipped": "− {} shipped"}
STOCK = ("on_hand", "counted", "system", "received", "returned", "shipped")


def plain(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".") if value != value.to_integral_value() else f"{value:,.0f}"


def level(stock):
    """Units on hand, available and position of one warehouse, with the sum written out."""
    held = stock.figures
    base = next((held[key] for key in ("counted", "on_hand", "system") if key in held), None)
    if base is None:
        return None
    moves = [SHOWN[key].format(plain(held[key])) for key in SHOWN if key in held]
    quantity = base + held.get("received", 0) + held.get("returned", 0) - held.get("shipped", 0)
    available = quantity - held.get("allocated", 0) - held.get("damaged", 0)
    return {"quantity": quantity, "available": available, "position": available + held.get("incoming", 0), "sum": f"{plain(base)} {' '.join(moves)}" if moves else ""}


def reorder(held, position):
    """(sentence, reorder now, point, how many) or None when there is nothing to decide with."""
    point, how = held.get("reorder_point"), "reorder point"
    if point is None and "demand_day" in held and "lead_days" in held:
        point = held["demand_day"] * held["lead_days"] + held.get("safety", 0)
        how = (
            f"reorder point {plain(held['demand_day'])} a day × {plain(held['lead_days'])} days"
            + (f" + {plain(held['safety'])} safety stock" if "safety" in held else "")
            + " ="
        )
    elif point is None and "safety" in held:
        point, how = held["safety"], "safety stock"
    if point is None:
        return None
    now = position <= point
    many = (held["target"] - position).to_integral_value(ROUND_CEILING) if "target" in held and now else None
    text = (
        f"{'Reorder now' if now else 'No reorder needed'}: the stock position of {plain(position)} is "
        f"{'below' if position < point else 'at' if position == point else 'above'} the "
        f"{how} {plain(point)}"
    )
    return text + (f"; order {plain(many)} to reach the target of {plain(held['target'])}" if many else "") + ".", now, point, many


def describe(stock, found):
    held, parts = stock.figures, []
    if found["sum"]:
        parts.append(f"on hand = {found['sum']} = {plain(found['quantity'])}")
    if "allocated" in held or "damaged" in held:
        less = "".join(f" − {plain(held[key])} {key}" for key in ("allocated", "damaged") if key in held)
        parts.append(f"available = {plain(found['quantity'])}{less} = {plain(found['available'])}")
    if "incoming" in held:
        parts.append(f"with {plain(held['incoming'])} on order the stock position is {plain(found['position'])}")
    return parts


def needed(held, found):
    want = held.get("needed")
    if want is None:
        return ""
    short = want - found["available"]
    if short <= 0:
        return f"The {plain(want)} units needed can be supplied from available stock ({plain(-short)} left)."
    return f"The {plain(want)} units needed cannot be supplied in full: {plain(short)} short."


def wanted_first(question, said):
    """The key of the sentence that answers what is asked first, or None; `said` holds the sentences this answer can give."""
    put = arah.asked(question)
    hits = [(match.start(), rank, key) for rank, (key, pattern) in enumerate(ASKS) if said.get(key) and (match := pattern.search(put))]
    return min(hits)[2] if hits else None


def in_order(question, lead, said):
    """The answer with the asked fact in its first sentence. `said` = {what it answers: (sentence there, the same sentence as an opening)}."""
    key = wanted_first(question, {name: pair[1] for name, pair in said.items()})
    rest = [there for name, (there, _) in said.items() if there and name != key and (key, name) != ("order", "reorder")]
    return " ".join(part for part in ([said[key][1], lead, *rest] if key else [lead, *rest]) if part)


def facing(text):
    """A sentence about the units needed, opened with yes or no."""
    return f"{'No' if 'cannot' in text else 'Yes'}, {text[0].lower()}{text[1:]}" if text else ""


def order_first(plan, held):
    """The opening for "how many should we order?"."""
    if not plan or not plan[3]:
        return plan[0] if plan else ""
    return f"Order {plain(plan[3])} units to reach the target of {plain(held['target'])}: {plan[0].split(': ', 1)[1].split(';')[0]}."


def lasts(text, held, found):
    """Days of cover, when the question asks for them."""
    if not COVER.search(text) or not held.get("demand_day") or found["available"] < 0:
        return ""
    return f"The stock lasts {round(found['available'] / held['demand_day'], 1).normalize():f} days at {plain(round(held['demand_day'], 2))} units a day. "


def not_sure(read, known, unsure):
    """(why no stock figure is given, whether the counts read can still be repeated as stated), or None when everything was understood."""
    if read.unread:
        named = ", ".join(u if isinstance(u, str) else plain(u) for u in unsure[:4])
        if any(isinstance(u, str) for u in unsure):
            why = f"it is not clear {named}" if named.startswith(("how", "what", "whether")) else f"{named} in the question was not understood"
        else:
            why = f"the figure {named} in the question was not understood" if len(unsure) == 1 else f"the figures {named} in the question were not understood"
        return why, not any(key in stock.figures for stock in read.places.values() for key in SHOWN)
    if unsure:
        return f"different figures are given for the same thing ({', '.join(u.replace('_', ' ') for u in unsure[:4])})", False
    for name, found in known.items():
        if found["quantity"] < 0:
            gone = read.places[name].figures["shipped"]
            return f"more units are said to have left ({plain(gone)}) than were there ({plain(found['quantity'] + gone)}), so a figure is missing or was misread", False
    return None


def cannot_tell(ask, read, known, unsure, sku):
    """The reply that says first what was not understood and gives no stock figure that depends on it; None when all is clear."""
    if not (doubt := not_sure(read, known, unsure)):
        return None
    why, stated = doubt
    kept = [f"{plain(found['quantity'])}{f' in {name}' if name else ''}" for name, found in known.items()] if stated else []
    says = f" Stated in the question, before that is settled: {', '.join(kept)} on hand." if kept else ""
    names = ", ".join(u.replace("_", " ") if isinstance(u, str) else plain(u) for u in unsure[:4])
    return reply(f"Cannot tell for certain: {why}.{says}", verdict="unknown", method=METHOD, confidence="unplaced",
                 fields={"sku": sku, "warehouse": ask.get("warehouse") or ", ".join(name for name in known if name) or None,
                         "quantity": sum(found["quantity"] for found in known.values()) if stated or not unsure else None, "as_of": None},
                 read={name or "not named": stock.figures for name, stock in read.places.items()},
                 limitations=[*([f"Not used, because the label is missing or repeated: {names}."] if unsure else []),
                              "The figures are those in the question; no warehouse system is read.",
                              "Write each figure with what it counts, for example 300 on hand, 40 received, 25 shipped."])


def shortage(text, held, found, unit):
    """Both figures of "report the free units and the shortage"; empty for any other question."""
    if not SHORTAGE.search(text) or "needed" not in held or found["available"] < 0:
        return ""
    return f"{plain(found['available'])} {unit} are free, shortage {plain(max(held['needed'] - found['available'], Decimal(0)))} for the {plain(held['needed'])} needed. "


def worth(text, price, held, total):
    """A sentence with the value of the stock, or of the gap between count and system, when the question asks for it and names one unit price."""
    if price is None or not re.search(r"\b(?:value|worth|cost)\b", arah.asked(text), re.I):
        return ""
    book = held.get("system", held.get("on_hand")) if "counted" in held else None
    if book is not None and re.search(r"\b(?:variance|difference|discrepanc\w+|gap)\b", arah.asked(text), re.I):
        return f" The gap is worth {abs(held['counted'] - book) * price:,.2f} at {price:,.2f} a unit."
    return f" The stock on hand is worth {total * price:,.2f} at {price:,.2f} a unit."


def counted(held, rule):
    if "counted" not in held or not (book := held.get("system", held.get("on_hand"))):
        return ""
    gap = held["counted"] - book
    share = abs(gap) * 100 / book
    if gap == 0:
        return "The count agrees with the system."
    size = "within" if share <= rule["count_gap_pct"] else "more than"
    return (
        f"The count is {plain(abs(gap))} {'below' if gap < 0 else 'above'} the system figure of {plain(book)} ({share:.1f} %, {size} the {rule['count_gap_pct']} % allowed)."
    )


def from_groups(ask, found, today):
    """The reply for groups that share units, inspected returns or a count with open postings (teras/stokkumpulan.py)."""
    sku = ask.get("sku") or None
    day = next((day for _, day in dates(ask.question, today)), None)
    return reply(found.text, value=found.quantity, unit="units", method=METHOD, confidence="unplaced" if found.quantity is None else "computed",
                 fields={"sku": sku, "warehouse": ask.get("warehouse") or None, "quantity": found.quantity, "as_of": day}, on_hand=found.on_hand, **found.more,
                 limitations=[*found.notes, "The figures are those in the question; no warehouse system is read."])


async def answer(ask, client):
    if grouped := next(filter(None, (reader.read(ask.question, ask.get("sku")) for reader in (stokkumpulan, kuarantin, daripadastok))), None):
        return from_groups(ask, grouped, client.now().date())
    text = ask.question or ". ".join(ask.params.values())
    text, price = stokpek.cost(text)
    text, until, late = stokpek.until(text, client.now().date())
    read = stok.read(text, ask.get("sku") if ask.question else "")
    sku, place = (ask.get("sku") if ask.question else read.sku or ask.get("sku")) or read.sku, ask.get("warehouse")
    levels = {name: level(stock) for name, stock in read.places.items()}
    known = {name: found for name, found in levels.items() if found}
    if not known:
        for stock in read.places.values():
            if "demand_day" in stock.figures and "lead_days" in stock.figures:
                _, _, point, _ = reorder(stock.figures, Decimal(0))
                safety = f" + {plain(stock.figures['safety'])} safety stock" if "safety" in stock.figures else ""
                sums = f"{plain(stock.figures['demand_day'])} a day × {plain(stock.figures['lead_days'])} days{safety}"
                return reply(f"The reorder point is {plain(point)} units: {sums}.", value=point, unit="units", method=METHOD,
                             confidence="partial" if read.unread else "computed",
                             fields={"sku": sku, "warehouse": place or None, "quantity": None, "as_of": None}, reorder_point=point,
                             limitations=["No units on hand were given, so whether to reorder now is not answered."])
        what = f" for {sku}" if sku else ""
        if not sku and not place:
            return missing(["the sku", "the stock figures (units on hand)"], EXAMPLE, METHOD)
        return reply(f"No stock figure{what}{f' in {place}' if place else ''} was given, so no count can be stated and none should be guessed. "
                     f"Ask for a WMS export, an ERP snapshot or an API feed with its time; no warehouse system is read here.",
                     verdict="no_record", method=METHOD, confidence="partial", fields={"sku": sku, "warehouse": place or None, "quantity": None, "as_of": None},
                     limitations=["Send the units on hand, and any allocated, damaged or incoming units."])
    wanted = (place or read.asked or "").lower()
    chosen = next((name for name in known if wanted and name and (wanted in name.lower() or name.lower() in wanted)), None)
    absent = bool(place) and chosen is None and any(known)
    if chosen is not None:
        known = {chosen: known[chosen]}
    general = read.places.get("", stok.Stock()).figures if len(known) == 1 else {}
    total = {key: sum(found[key] for found in known.values()) for key in ("quantity", "available", "position")}
    names = [name for name in known if name]
    where = f" in {place or names[0]}" if len(known) == 1 and (place or names) else f" in {len(known)} warehouses" if len(known) > 1 else ""
    goods = f"{read.unit} of {sku or 'the item'}" if sku or read.unit == "units" else read.unit
    if body := cannot_tell(ask, read, known, list(read.unread) or [label for name in known for label in read.places[name].twice], sku):
        return body
    if len(known) == 1:
        name, found = next(iter(known.items()))
        held = general | read.places[name].figures
        parts, plan = describe(read.places[name], found), reorder(held, found["position"])
        free = found["available"] != found["quantity"]
        left = plain(found["available"]) if found["available"] > 0 else "none"
        lead = (shortage(text, held, found, read.unit) + lasts(text, held, found) + f"{plain(found['quantity'])} {goods} are on hand{where}"
                + (f", {left} of them available" if free else "") + ".")
        sums = f"Worked out: {'; '.join(parts)}." if parts else ""
        can, count, turn = needed(held, found), counted(held, {"count_gap_pct": read.margin or ask.options["count_gap_pct"]}), plan[0] if plan else ""
        spare = f"{left} {goods} are available{where}, out of {plain(found['quantity'])} on hand.".replace("none ", "No ", 1) if free else ""
        said = {"needed": (can, facing(can)), "count": (count, count), "available": ("", spare), "order": ("", order_first(plan, held)), "reorder": (turn, turn)}
        told = wanted_first(text, {key: pair[1] for key, pair in said.items()}) == "available"   # its opening names the units on hand too
        body = in_order(text, " ".join(part for part in ("" if told else lead, sums) if part), said)
    else:
        plan, held = None, {}
        free = total["available"] != total["quantity"]
        spare = free and wanted_first(text, {"available": True})
        body = (
            (f"{plain(total['available'])} {goods} are available{where}, out of {plain(total['quantity'])} on hand: " if spare
             else f"{plain(total['quantity'])} {goods} are on hand{where}: ")
            + "; ".join(
                f"{name or 'not named'} {plain(found['quantity'])}" + (f" ({plain(found['available'])} available)" if found["available"] != found["quantity"] else "")
                for name, found in known.items()
            )
            + "."
            + (f" Available in total: {plain(total['available'])}." if free and not spare else "")
        )
        want = next((stock.figures["needed"] for stock in read.places.values() if "needed" in stock.figures), None)
        if want is not None:
            most = max(known, key=lambda name: known[name]["available"])
            alone = f"{most} alone has {plain(known[most]['available'])}, {'enough' if known[most]['available'] >= want else 'not enough'}"
            can = needed({"needed": want}, total)
            single = re.search(r"\b(?:single|one)\s+(?:warehouse|depot|location|site|store)\b", arah.asked(text), re.I)
            first = f"{'No' if 'not enough' in alone else 'Yes'}, {alone}." if single else facing(can)
            body = in_order(text, body, {"needed": (f"{can} {alone}.", first + (f" {can}" if single else f" {alone}."))})
    body += worth(text, price, held, total["quantity"])
    if total["available"] < 0:
        body += f" More units are promised than exist: {plain(-total['available'])} short."
    if absent:
        body += f" The question gives no figure for {place}; the figures are for {', '.join(names)}."
    day = until or next((day for _, day in dates(text, client.now().date())), None)
    return reply(
        body, value=total["quantity"], unit=read.unit, method=METHOD,
        confidence="partial" if absent or read.aside else "computed",
        fields={"sku": sku, "warehouse": place or ", ".join(names) or None, "quantity": total["quantity"], "as_of": day},
        available=total["available"],
        stock_position=total["position"],
        reorder_now=plan[1] if plan else None,
        reorder_point=plan[2] if plan else None,
        order_quantity=plan[3] if plan else None,
        by_warehouse={name or "not named": {"on_hand": found["quantity"], "available": found["available"]} for name, found in known.items()},
        read={name or "not named": stock.figures for name, stock in read.places.items()},
        limitations=[
            *([f"Left out, because it came after {until}: {'; '.join(late[:4])}."] if late else []),
            *([f"Not used in the sum: {', '.join(read.aside[:4])}."] if read.aside else []),
            "The figures are those in the question; no warehouse system is read.",
            "Movements (received, shipped) are taken as not yet part of the stated stock.",
        ],
    )
