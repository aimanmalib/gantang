"""Is a payment identifier well formed: a card number (Luhn and length), a BIN (published network ranges), an IBAN (mod 97) or an ABA routing number."""
import re

from teras import arah, bayaran, daftarbin
from teras.balasan import missing, reply
from teras.tetapan import limits

VERSION = "1.1.0"
METHOD = ("Arithmetic on the identifier: a card number must pass the Luhn check (ISO/IEC 7812-1) and have a length its network "
          "publishes; a BIN (first 6 to 8 digits) must fall in a network's published IIN range, the longest matching prefix deciding; an IBAN must have "
          "its country's length in the SWIFT IBAN Registry and leave 1 under ISO 7064 mod 97-10; an ABA routing number must pass the 3-7-1 checksum and "
          "start with a Federal Reserve routing symbol. For an IBAN the mod 97 remainder, the check digits it needs and the bank code inside it are given. "
          "The issuer, country and kind of a card are read from the community list bin-list-data when asked, or from a list in the "
          "question. Several identifiers in one question are each tested. Ranges and lengths are in config/bayaran.yaml.")
WHY_DISTINCT = "Checks card numbers, BINs, IBANs and routing numbers with the published checksums and ranges, says which check failed, and masks card numbers."
EXAMPLE = "Is BIN 457173 a valid card prefix, and which network is it?"
IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){10,32}(?![A-Za-z0-9])")
CARD = re.compile(r"(?<![\d-])\d(?:[ -]?\d){11,18}(?![\d-])")
BIN_TEXT = re.compile(r"\b(?:bin|iin|prefix)\b\D{0,20}?(?<!\d)(\d(?: ?\d){3,9})(?!\d)", re.I)
CARD_WORDS = re.compile(r"\b(?:bins?|iins?|prefix|cards?|network|issuer)\b", re.I)
DIGITS = re.compile(r"(?<![\d-])\d{9}(?![\d-])")
# What no figure in the number tells, with the words that ask for it.
UNREAD = {"which bank it belongs to": re.compile(r"\b(?:which|what|whose|name of the) (?:bank|issuer|institution)\b|\bissu(?:er|ing bank)\b"
                                             r"|\bbank (?:is|does|issued|holds|name)\b|\bwho issued\b|\bbank,? (?:and )?BIC\b|\bBIC\b"
                                             r"|\b(?:associated|affiliated) with\b|\bissued by\b", re.I),
          "whether it is a prepaid, debit or credit card": re.compile(
              r"\bpre-?paid\b|\bdebit\b|\bcredit (?:or|vs)\b|\b(?:is|are) (?:it|this|they|these) (?:a )?credit\b|\bcard type\b|\bwh(?:at|ich) (?:type|kind) of card\b", re.I),
          "which country it was issued in": re.compile(r"\b(?:which|what) country\b|\bcountry of issue\b|\bissuing country\b|\bissued in\b", re.I),
          "whether a charge goes through": re.compile(r"\bdeclin\w+|\battach\w*"
                                                       r"|\bgo(?:es)?\s+through\b|\b(?:charge|payment)\b[^.?!]*\b(?:succeed|accepted|approved|work)\b", re.I),
          "whether it is active, funded or stolen": re.compile(r"\b(?:stolen|active|funds|balance|blocked|expired|still open)\b", re.I)}
CHECKED = re.compile(r"\b(?:valid\w*|correct|network|brand|scheme|well[- ]formed|checksum|luhn|genuine|check digits?)\b", re.I)
LIMIT = "Only the structure is checked: a well-formed number can still be closed, blocked or never issued."


def plain(value):
    return re.sub(r"\D", "", str(value))


def card_reply(digits, from_bin_param):
    found = bayaran.network(digits)
    lengths = found.lengths if found else tuple(range(bayaran.settings()["card_digits"][0], bayaran.settings()["card_digits"][1] + 1))
    passes, sized = bayaran.luhn(digits), len(digits) in lengths
    valid = passes and sized
    shown, name = bayaran.masked(digits), found.name if found else None
    if valid:
        text = f"Yes, the card number {shown} is structurally valid: it passes the Luhn check" + (f" and is a {len(digits)}-digit {name} number." if name else ".")
    elif not passes:
        text = f"No, the card number {shown} is not valid: it fails the Luhn check."
    else:
        sizes = ", ".join(map(str, lengths))
        text = f"No, the card number {shown} is not valid: {name or 'card'} numbers have {sizes} digits, this one has {len(digits)}."
    notes = [] if name else ["Its prefix is in no network range listed here, so the network is not named."]
    if from_bin_param:
        notes.append("A full card number was sent as the BIN; only its first six and last four digits are shown back.")
    return reply(text, verdict="valid" if valid else "invalid", method=METHOD, confidence="computed" if name else "partial",
                 fields={"network": name, "issuing_bank": None, "issuing_country": None, "valid": valid, "card_type": None},
                 checks={"luhn": passes, "length": len(digits), "lengths_published": list(lengths)}, kind="card number",
                 limitations=[*notes, LIMIT, "The issuing bank, country and card type are not looked up: no official open register of BINs exists."])


def bin_reply(digits):
    low, high = bayaran.settings()["bin_digits"]
    if not low <= len(digits) <= high:
        return missing([f"a BIN of {low} to {high} digits ({digits} has {len(digits)})"], EXAMPLE, METHOD)
    found = bayaran.network(digits)
    if found:
        text = f"Yes, BIN {digits} is a valid {found.name} prefix: it falls in a range {found.name} publishes."
    else:
        text = f"No, BIN {digits} is not a valid card prefix: it falls in no published card network range."
    return reply(text, verdict="valid" if found else "invalid", method=METHOD, confidence="single",
                 fields={"network": found.name if found else None, "issuing_bank": None, "issuing_country": None, "valid": bool(found), "card_type": None},
                 kind="BIN", limitations=["A BIN has no check digit, so only its range is checked.", LIMIT,
                                          "The issuing bank, country and card type are not looked up: no official open register of BINs exists."])


def iban_reply(text):
    held = bayaran.iban(text)
    valid = held.checksum_ok and held.length_ok is not False
    wanted = bayaran.settings()["iban_lengths"].get(held.country)
    if valid:
        sentence = f"Yes, the IBAN {held.text} is structurally valid: its check digits leave 1 under mod 97" + (
            f" and it has the {wanted} characters {held.country} uses." if wanted else ".")
    elif not held.checksum_ok:
        sentence = (f"No, the IBAN {held.text} is not valid: its check digits fail the mod 97 test (remainder {held.remainder}, not 1). "
                    f"The check digits it needs are {held.check_digits}, not {held.text[2:4]}.")
        if wanted:
            sentence += f" Its length is {'right' if held.length_ok else 'wrong'}: {len(held.text)} characters, {held.country} uses {wanted}."
    else:
        sentence = f"No, the IBAN {held.text} is not valid: {held.country} IBANs have {wanted} characters, this one has {len(held.text)}."
    if held.bank_code:
        sentence += f" Its bank code is {held.bank_code}."
    notes = [] if wanted else [f"{held.country} is not in the IBAN registry table here, so only the check digits were tested."]
    return reply(sentence, verdict="valid" if valid else "invalid", method=METHOD, confidence="computed" if wanted else "partial",
                 fields={"network": "IBAN", "issuing_bank": None, "issuing_country": held.country, "valid": valid, "card_type": None},
                 checks={"mod97": held.checksum_ok, "remainder": held.remainder, "length": len(held.text), "length_registered": wanted}, kind="IBAN",
                 check_digits_needed=held.check_digits, bank_code=held.bank_code,
                 limitations=[*notes, LIMIT, "The bank code inside the IBAN is not looked up."])


def aba_reply(digits):
    passes, known = bayaran.aba(digits)
    valid = passes and known
    if valid:
        text = f"Yes, the routing number {digits} is structurally valid: it passes the ABA 3-7-1 checksum."
    elif not passes:
        text = f"No, the routing number {digits} is not valid: it fails the ABA 3-7-1 checksum."
    else:
        text = f"No, the routing number {digits} is not valid: no Federal Reserve routing symbol starts with {digits[:2]}."
    return reply(text, verdict="valid" if valid else "invalid", method=METHOD, confidence="computed",
                 fields={"network": "ABA routing number", "issuing_bank": None, "issuing_country": "US", "valid": valid, "card_type": None},
                 checks={"checksum": passes, "prefix_assigned": known}, kind="ABA routing number", routing=digits,
                 limitations=[LIMIT, "The bank that holds the routing number is not looked up."])


LISTED = ("bank", "prepaid", "country")   # what a BIN list tells


def faced(body, question, listed=False):
    """The reply turned to the question: what cannot be read from a number is said first, and the check never stands as a yes to it."""
    asked = [what for what, words in UNREAD.items() if words.search(question)]
    if body.get("verdict") not in ("valid", "invalid"):
        return body
    if body.get("issuing_country"):   # an IBAN and a routing number name their country
        asked = [what for what in asked if "country" not in what]
    if listed:
        asked = [what for what in asked if not any(word in what for word in LISTED)]
    if not asked:
        return body
    if listed:
        return body | {"answer": f"{body['answer']} Cannot tell {' or '.join(asked)}."}
    cannot = f"Cannot tell {' or '.join(asked)}: only the number itself is checked, no register of banks or cards is read."
    text = f"{body['answer']} {cannot}" if CHECKED.search(question) or body["kind"] == "ABA routing number" else f"{cannot} {arah.plain_lead(body['answer'])}"
    return body | {"answer": text, "confidence": limits()["confidence"]["partial"], "confidence_rule": "partial"}


def on_network(body, question):
    """A valid number of another network than the one the question names is no yes."""
    named, network = bayaran.networks_named(question), body.get("network")
    if body.get("kind") not in ("BIN", "card number") or not body.get("valid") or not network or not named or network in named:
        return body
    what = body["answer"].removeprefix("Yes, ").split(" is ")[0]
    return body | {"answer": f"No, {what} is not {' or '.join(sorted(named))}: it is {network}. {arah.plain_lead(body['answer'])}"}


def others(text, first):
    """Replies for the further identifiers a question names, each tested like the first; at most three."""
    rule, more = bayaran.settings(), []
    more += [iban_reply(m.group()) for m in IBAN.finditer(text) if m.group()[:2] in rule["iban_lengths"]]
    rest = IBAN.sub(" ", text)
    cards = [plain(m.group()) for m in CARD.finditer(rest)]
    more += [card_reply(digits, False) for digits in cards]
    if first["kind"] != "IBAN" and re.search(rule["aba_words"], rest, re.I):
        more += [aba_reply(m.group()) for m in DIGITS.finditer(rest)]
    if first["kind"] == "ABA routing number" and (m := BIN_TEXT.search(rest)) and len(plain(m[1])) <= rule["bin_digits"][1]:
        more.append(bin_reply(plain(m[1])))
    fresh = {body["answer"]: body for body in more if body["answer"] != first["answer"]}
    return list(fresh.values())[:3]


def detailed(body, question):
    """The length of a network's cards, or the Federal Reserve district of a routing number, when the question asks for it."""
    more = ""
    if body["kind"] == "BIN" and body["valid"] and re.search(r"\b(?:how many digits|length|how long)\b", question, re.I):
        *most, last = map(str, bayaran.settings()["networks"][body["network"]]["lengths"])
        more = f" {body['network']} card numbers have {', '.join(most) + ' or ' if most else ''}{last} digits."
    asks_district = body["kind"] == "ABA routing number" and body["valid"] and re.search(r"\bdistrict\b|\bfederal reserve\b", question, re.I)
    if asks_district and (held := bayaran.district(body["routing"])):
        more = f" Its first two digits stand for Federal Reserve district {held[0]} ({held[1]})."
    return body | {"answer": body["answer"] + more}


TEST_MODE = re.compile(r"\bstripe\b", re.I)   # another processor gives the same numbers other outcomes


CHARGE = re.compile(r"\b(?:charges?d?|payments?|go(?:es)?\s+through|succeed\w*|declined?|declines|approved?|accepted|work)\b", re.I)


def in_test_mode(question):
    """The reply for a test card of Stripe whose outcome its documentation lists, or None."""
    if not (TEST_MODE.search(question) and CHARGE.search(question)):
        return None
    rule, numbers = bayaran.settings()["test_cards"], {plain(m.group()) for m in CARD.finditer(question)}
    if len(numbers) != 1 or not (held := rule["cards"].get(digits := numbers.pop())):
        return None
    body, goes = card_reply(digits, False), held["charge"]
    lead = "Yes, the charge succeeds" if goes else "No, the charge is declined"
    text = f"{lead} in Stripe test mode: card {bayaran.masked(digits)} {held['says']}."
    if body["valid"] and not goes:
        text += " Passing the Luhn check says only that the number is well formed."
    return body | {"answer": text, "verdict": "succeeds" if goes else "declined", "decline_code": held.get("code"), "test_card": True,
                   "evidence": [{"source": "Stripe documentation, test card numbers", "url": rule["url"], "retrieved_at": rule["read"]}],
                   "limitations": ["A test card works in Stripe's test mode only; the outcome is the one Stripe's documentation lists, no charge was made.", LIMIT]}


WHOSE = re.compile(r"\b(?:issu\w+|banks?|countr\w+|card type|type of card|wh(?:at|ich) cards?|belongs?|debit|credit|pre-?paid|look ?up|details|identify|whose)\b", re.I)


async def with_issuer(client, body, ask):
    """The reply with what a BIN list says of the card, when the question asks for it: the list that the question brings, else the community list."""
    digits = plain(ask.get("bin")) if body.get("kind") == "BIN" else ""
    found = digits or next((plain(m.group()) for m in (CARD if body.get("kind") == "card number" else BIN_TEXT).finditer(ask.question)), "")
    digits = plain(re.search(r"\d[\d ]*", found)[0]) if re.search(r"\d", found) else ""
    if body.get("kind") not in ("BIN", "card number") or len(digits) < 6 or not WHOSE.search(ask.question):
        return body, False
    row, reading = await daftarbin.find(client, digits, ask.question, bayaran.settings()["bin_list"])
    if row is None:
        return body, False
    source = "the list in the question" if row.given else f"{bayaran.settings()['bin_list']['name']}, a community list"
    told = f"BIN {row.number} is {row.told()}, by {source}."
    text = f"{told} {arah.plain_lead(body['answer'])}" if body["kind"] == "BIN" else f"{body['answer']} {told}"
    return body | {"answer": text, "issuing_bank": row.issuer or None, "issuing_country": row.code or row.country or None, "card_type": row.kind.lower() or None,
                   "card_level": row.level or None, "brand_listed": row.brand or None, "confidence": limits()["confidence"]["single"], "confidence_rule": "single",
                   "evidence": [*body.get("evidence", []), *([reading.evidence(bin=row.number)] if reading else [])],
                   "limitations": [LIMIT, "No official open register of BINs exists: a list names the issuer as somebody reported it, and it can be out of date."]}, True


async def answer(ask, client):
    if tested := in_test_mode(ask.question):
        return tested
    first = await checked(ask)
    if first.get("verdict") not in ("valid", "invalid"):
        return first
    bodies = [detailed(on_network(body, ask.question), ask.question) for body in (first, *others(ask.question, first))]
    bodies[0], listed = await with_issuer(client, bodies[0], ask)
    if len(bodies) == 1:
        return faced(bodies[0], ask.question, listed)
    bodies.sort(key=lambda body: body["kind"] != "BIN")   # the BIN is what the intent asks for
    valid = all(body["valid"] for body in bodies)
    whole = bodies[0] | {"answer": " ".join(body["answer"] for body in bodies), "valid": valid, "verdict": "valid" if valid else "invalid",
                         "identifiers": [{key: body[key] for key in ("kind", "network", "valid", "checks") if key in body} for body in bodies]}
    asked = [what for what, words in UNREAD.items() if words.search(ask.question) and not (listed and any(word in what for word in LISTED))]
    if not asked:
        return whole
    cannot = f" Cannot tell {' or '.join(asked)}: only the numbers themselves are checked, no register of banks or cards is read."
    return whole | {"answer": whole["answer"] + cannot, "confidence": limits()["confidence"]["partial"], "confidence_rule": "partial"}


async def checked(ask):
    text, rule = ask.question, bayaran.settings()
    given = plain(ask.get("bin"))
    sent = ask.get("bin").strip()   # an IBAN or a routing number may be sent in the only parameter there is
    if m := IBAN.fullmatch(sent.upper()) or IBAN.search(text):
        if m.group() == sent.upper() or re.search(rule["iban_words"], text, re.I) or m.group()[:2] in rule["iban_lengths"]:
            return iban_reply(m.group())
    if len(given) == 9 and (re.search(rule["aba_words"], text, re.I) or not CARD_WORDS.search(text)):
        return aba_reply(given)
    if len(given) > rule["bin_digits"][1]:
        return card_reply(given, True)
    cards = [plain(m.group()) for m in CARD.finditer(text)]
    if cards:
        return card_reply(cards[0], False)
    routing = DIGITS.search(text)
    if routing and re.search(rule["aba_words"], text, re.I):
        return aba_reply(routing.group())
    if given:
        return bin_reply(given)
    if m := BIN_TEXT.search(text):
        return bin_reply(plain(m.group(1)))
    low, high = rule["bin_digits"]
    alone = re.findall(rf"(?<![\w.,-])\d{{{low},{high}}}(?![\w-]|[.,]\d)", text)   # "Is 622126 a valid BIN?": the number comes before the word
    if len(alone) == 1 and CARD_WORDS.search(text):
        return bin_reply(alone[0])
    return missing(["the BIN (first 6 to 8 digits of a card), or a card number, IBAN or ABA routing number"], EXAMPLE, METHOD)
