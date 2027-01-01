"""Product check: the check digit of the number on the product, who issued it, recall notices, and the signs the question reports."""

import asyncio
import re
from decimal import Decimal

from teras import arah, aturankod, kodproduk, petunjuk, tagdinamik
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.soalan import tokens
from teras.tetapan import product_codes

VERSION = "1.2.0"
METHOD = (
    "The check digit of every GTIN / UPC / EAN, ISBN, IMEI or VIN in the question is computed again. A number that fails cannot be one its issuer gave out. The first three "
    "digits of a GTIN name the GS1 office that licensed it. Recall notices are searched by that number and by the product name (CPSC; FDA food, drug and device "
    "reports). Signs the question itself reports, and an asking price under half of the retail price it gives, are weighed clause by clause and named; a rule for the maker's "
    "codes that the question states is applied to the code on the item. A correct number alone "
    "is never called authentic: it can be copied."
)
WHY_DISTINCT = "Recomputes the check digit, names the office that issued the number and searches two recall registers, and says plainly that a valid number does not "
"prove a product is genuine."
EXAMPLE = "Is the product with UPC 898940001016 genuine, and has it been recalled?"
NAME = re.compile(r"(?<![\w-])[a-z]?[A-Z0-9][\w'’&+.-]*(?:\s+[a-z]?[A-Z0-9][\w'’&+.-]*)*")
VALID = re.compile(r"\b(?:valid|check[- ]?digit|correct|exists?)\b", re.I)
NUMBER_ASKED = re.compile(r"\b(?:real|genuine|valid)\s+(?:barcode|bar code|book number|product number|UPC|EAN|GTIN|ISBN|VIN|IMEI|code|number)\b", re.I)
GENUINE = re.compile(r"\b(?:authentic\w*|genuine|real|fake|counterfeit|legit\w*|original)\b", re.I)
ISSUER = re.compile(r"\bGS1\b|\bprefix\b|\b(?:issued|issuer|issuing|assigned|registered|licen[sc]ed)\b|\b(?:which|what)\s+countr(?:y|ies)\b", re.I)
MADE = re.compile(r"\b(?:made|manufactured|produced)\s+in\b|\bcountry\s+of\s+(?:origin|manufacture)\b", re.I)
DIGIT_ASKED = re.compile(r"\b(?:what|which)\b[^?]*\bcheck[- ]?digit\b", re.I)
QUOTED = re.compile(r"[\"“]([^\"”]{2,80})[\"”]")
BARCODE_FINE = re.compile(r"\b(?:upc|ean|gtin|bar ?code)\b[^.;?!]{0,40}\b(?:valid|correct|scans|matches)\b|\bvalid (?:upc|ean|gtin|bar ?code)\b", re.I)
RETAIL = re.compile(r"\b(?:retails?|rrp|msrp|normally|usually|normal price|list price|worth|original(?:ly)?|full price)\b[^.;$€£]{0,30}$", re.I)
ASKING = re.compile(r"\b(?:for|at|asks?|asking|paid|listed|priced|sells?|selling|sold|offered|costs?|only|price)\b[^.;$€£]{0,30}$", re.I)


def product_name(ask, spans, rule):
    """The product parameter without its number, else quoted words, else the longest run of capitalised words that are not question words."""
    given, text = ask.get("product"), ask.question
    if given:
        for code_span in sorted(kodproduk.codes(given)[1], reverse=True):
            given = given[: code_span[0]] + " " + given[code_span[1] :]
        words = [word.strip(".,;:()'\"") for word in given.split()]
        return " ".join([word for word in words if word and word not in rule["not_names"]][: rule["name_words_max"]])
    for start, end in spans:
        text = text[:start] + "." * (end - start) + text[end:]
    if quoted := QUOTED.search(text):
        return " ".join(quoted.group(1).split()[: rule["name_words_max"]])
    best = []
    for match in NAME.finditer(text):
        words = [word.strip(".'’") for word in match.group().split()]
        while words and (words[0] in rule["not_names"] or words[0].isdigit()):
            words.pop(0)
        while words and words[-1] in rule["not_names"]:
            words.pop()
        words = [word for word in words if word]
        if len(words) > len(best) and any(re.search(r"[A-Za-z]{2}", word) for word in words):
            best = words
    return " ".join(best[: rule["name_words_max"]])


REPORTED = re.compile(r"\b(?:with|has|have|had|but|because|and (?:the|its|there))\b[^.?,]*$")  # "is it real with glue stains?" reports the stains


def found_signs(text, rule):
    """([bad], [ok]) phrases reported in the question. "Not a replica" or "is it a replica?" reports nothing."""
    low, out = text.lower().replace("’", "'"), []
    for kind in ("bad", "ok"):
        hits = []
        for phrase in rule["signals"][kind]:
            for match in re.finditer(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", low):
                before = low[max(0, match.start() - 30) : match.start()]
                asked = "?" in low[match.end() : match.end() + 60].split(".")[0] and re.search(r"\b(?:is|was|are|if|whether|or)\b[^.]*$", before)
                asked = asked and not REPORTED.search(before)
                if not asked and not re.search(r"\b(?:not|never|isn't|wasn't|without|no)\s+(?:\w+\s+){0,2}$", before):
                    hits.append(phrase)
                    break
        out.append(hits)
    return out


def cheap(text, rule):
    """'the asking price is 12 % of the retail price', when the question gives both in one currency and the share is low."""
    money = [token for token in tokens(text) if token.kind == "money"]
    retail = next((t for t in money if RETAIL.search(text[max(0, t.start - 45) : t.start])), None)
    asking = next((t for t in money if t is not retail and ASKING.search(text[max(0, t.start - 45) : t.start])), None)
    if not retail or not asking or retail.extra != asking.extra or not retail.value or asking.value >= retail.value * Decimal(str(rule["cheap_below"])):
        return None
    return f"the asking price is {asking.value * 100 / retail.value:.0f} % of the retail price given"


def words_in(name, text):
    """Every word of the name stands in the text; "Note 7" is also found as "Note7"."""
    low, name = (re.sub(r"([a-z])(\d)", r"\1 \2", part.lower()) for part in (text, name))
    return all(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low) for word in name.split())


async def cpsc(client, name, codes):
    """[(notice, by number?)], readings."""
    asked = [({"format": "json", "RecallTitle": name.split()[0]}, None)] if name else []  # a title may put words between the brand and the model
    for code in codes:
        asked += [({"format": "json", "RecallDescription": form}, code) for form in kodproduk.written(code) if "-" in form and len(form) > 12 or form == code.text]
    readings = await asyncio.gather(*(client.fetch("cpsc", params=params) for params, _ in asked))
    hits = {}
    for (_, code), reading in zip(asked, readings, strict=True):
        for row in reading.json() or []:
            if code or words_in(name, row["Title"]):
                held = hits.get(row["RecallNumber"])
                hits[row["RecallNumber"]] = {
                    "title": row["Title"],
                    "date": row["RecallDate"][:10],
                    "url": row["URL"],
                    "by_number": bool(code) or bool(held and held["by_number"]),
                    "register": "CPSC",
                }
    return list(hits.values()), readings


async def fda(client, kind, name, codes):
    forms = [form for code in codes for form in kodproduk.written(code)]
    terms = [f'"{form}"' for form in forms] + ([f'product_description:"{re.sub(chr(34), "", name)}"'] if name else [])
    reading = await client.fetch(
        "openfda", path=f"/{kind}/enforcement.json", params={"search": " ".join(terms), "sort": "recall_initiation_date:desc", "limit": 25}, empty=404
    )
    hits = {}
    for row in reading.json().get("results") or []:
        whole = f"{row['product_description']} {row['code_info']}"
        by_number = any(re.search(rf"(?<!\d){re.escape(form)}(?!\d)", whole) for form in forms)
        if by_number or name and words_in(name, row["product_description"]):
            day = row["recall_initiation_date"]
            about = " ".join(row["product_description"].split())
            hits.setdefault(
                row["event_id"],
                {
                    "title": f"{row['recalling_firm']}: {about[:90]}{'...' if len(about) > 90 else ''} ({row['classification']})",
                    "register": "FDA",
                    "date": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                    "url": reading.url,
                    "by_number": by_number,
                },
            )
    return list(hits.values()), [reading]


async def recalls(client, name, codes):
    """(notices newest first, evidence, registers that did not answer)."""
    good = [code for code in codes if code.kind == "GTIN" and code.ok]
    if not name and not good:
        return [], [], []
    jobs = {"CPSC": cpsc(client, name, good)} | {f"FDA {kind}": fda(client, kind, name, good) for kind in ("food", "drug", "device")}
    results, notices, evidence, down = await asyncio.gather(*jobs.values(), return_exceptions=True), [], [], []
    for register, result in zip(jobs, results, strict=True):
        if isinstance(result, SourceDown):
            down.append(register)
        elif isinstance(result, BaseException):
            raise result
        else:
            notices += result[0]
            evidence += [reading.evidence() for reading in result[1]]
    return sorted(notices, key=lambda n: (n["by_number"], n["date"]), reverse=True), evidence, down


def recall_text(notices, down, name, codes, most):
    looked = " or ".join(part for part in ("this number" if any(c.kind == "GTIN" and c.ok for c in codes) else "", f'the name "{name}"' if name else "") if part)
    if not looked:
        return ""
    exact = [notice for notice in notices if notice["by_number"]]
    if exact:
        text = f' Recalled: this number is on {exact[0]["register"]} recall notice "{exact[0]["title"]}" of {exact[0]["date"]}.'
    elif notices:
        shown = "; ".join(f'"{n["title"]}" ({n["register"]}, {n["date"]})' for n in notices[:most])
        text = f" Recall notices that name {name}: {len(notices)}, newest first: {shown}. Compare the model; a name in a notice does not mean this item is recalled."
    else:
        text = f" No recall notice found for {looked}."
    return text + (f" Not searched, because it did not answer: {', '.join(down)}." if down else "")


def code_text(code):
    if code.ok is False:
        return f"the {code.kind} {code.text} is not valid: {code.detail}"
    text = f"the {code.kind} {code.text}{' is valid' if code.ok else ''}: {code.detail}"
    if place := kodproduk.prefix(code):
        digits, office, special = place
        text += f", prefix {digits} = {special}" if special else f", prefix {digits} issued by GS1 {office}" if office else f", but prefix {digits} is not assigned by GS1"
    return text


def number_answer(codes, question):
    """The answer to a question about the number itself, with the asked fact first: who issued it, where it was made, or its check digit. "" for any other."""
    put = arah.asked(question) or question
    placed = [(code, kodproduk.prefix(code)) for code in codes if kodproduk.prefix(code)]
    if not placed or GENUINE.search(put) or re.search(r"\brecall", put, re.I):
        return ""
    code, (digits, office, special) = placed[0]
    if DIGIT_ASKED.search(put):
        return f"The check digit is {kodproduk.gtin_digit(code.text[:-1])}: {'; '.join(code_text(code) for code, _ in placed)}."
    if MADE.search(put):
        lead = "The number does not tell where a product was made"
    elif not ISSUER.search(put):
        return ""
    elif code.ok is False:
        lead = "No GS1 office issued it as written, because its check digit is wrong" + (f"; prefix {digits} belongs to GS1 {office}" if office else "")
    else:
        lead = f"GS1 {office} issued it" if office else "No single GS1 office issued it" if special else "No GS1 office issued it"
    return f"{lead}: {'; '.join(code_text(code) for code, _ in placed)}. The prefix names the office that licensed the number, not the country of make."


def verdict_of(codes, bad, ok, firm):
    """(verdict of the specification, authentic, rule for the confidence)."""
    unassigned = any((place := kodproduk.prefix(code)) and not place[1] and not place[2] for code in codes)
    if any(code.ok is False for code in codes):
        return "Likely counterfeit", False, "single"
    if firm or len(bad) > len(ok):
        return "Likely counterfeit", False, "partial"
    if ok and not bad and not unassigned:
        return "Likely authentic", True, "partial"
    return "Inconclusive", None, "partial"


def described(question, bad, ok, rule):
    """The clauses of the question that speak for or against the item and hold none of the phrases found already, and the codes set beside a rule the question states."""
    signs = [s for s in petunjuk.read(question, rule["evidence"]) if not any(phrase in s.text.lower().replace("’", "'") for phrase in bad + ok)]
    kept, codes = [], aturankod.judged(question)
    for sign in signs:
        if not (codes and aturankod.ONLY.search(sign.text)):
            kept.append(sign)
    kept += [petunjuk.Sign(fits, said, not fits) for fits, said in codes]
    return [s.text for s in kept if not s.good], [s.text for s in kept if s.good], any(s.firm for s in kept if not s.good)


async def answer(ask, client):
    rule = product_codes()
    text = " ".join(part for part in (ask.get("product"), ask.question) if part)
    if copy := tagdinamik.read(ask.question):
        return reply(copy[1], method=METHOD, confidence="partial", fields={"product": ask.get("product") or None, "verdict": copy[0], "authentic": None},
                     limitations=["Judged from the description of the tag; no tag was read."])
    codes, _ = kodproduk.codes(text)
    name = product_name(ask, kodproduk.codes(ask.question)[1], rule)
    bad, ok = found_signs(text, rule)
    more_bad, more_ok, firm = described(ask.question, bad, ok, rule)
    bad, ok = bad + more_bad, ok + more_ok
    if low := cheap(text, rule):
        bad.append(low)
    if not codes and not name and not bad and not ok:
        return missing(["the product (its name, or the number printed on it)"], EXAMPLE, METHOD)
    about = "" if bad or ok else number_answer(codes, ask.question)
    if about:   # nothing but the number is asked, so no product name is looked up
        name = name if ask.get("product") else ""
    skip = about or (bad or ok) and not codes and "recall" not in ask.question.lower()   # with signs to weigh, notices that only share a brand's name say nothing
    notices, evidence, down = ([], [], []) if skip else await recalls(client, name, codes)
    verdict, authentic, confidence = verdict_of(codes, bad, ok, firm)
    subject = name or "this product"
    facts = [code_text(code) for code in codes]
    if bad:
        facts.append(f"warning signs reported: {'; '.join(bad)}")
    if ok:
        facts.append(f"good signs reported: {'; '.join(ok)}")
    if not facts:
        facts.append("no number with a check digit and no sign for or against was given; the maker or an authorised dealer has to check the item or its serial number")
    if authentic is None and any(code.ok for code in codes) or authentic is False and not codes and BARCODE_FINE.search(ask.question):
        facts.append("a valid number can be copied onto a fake")
    recall, told = "" if skip else recall_text(notices, down, name, codes, rule["recalls_shown"]), "; ".join(facts) + "."
    asked = NUMBER_ASKED.search(ask.question) or VALID.search(ask.question) and not GENUINE.search(ask.question)
    if about:
        sentence, confidence = about, "single"
    elif codes and asked and not bad:
        fine = all(code.ok is not False for code in codes)
        sentence = f"{'Yes' if fine else 'No'}: {told}{recall}"
    else:
        sentence = {
            True: f"Likely authentic: {subject}. ",
            False: f"No, {subject} is likely counterfeit: ",
            None: f"Inconclusive: a number or a name cannot prove that {subject} is genuine. ",
        }[authentic]
        sentence += told if authentic is False else told[0].upper() + told[1:]
        first = "recall" in ask.question.lower() and recall and not GENUINE.search(ask.question)
        sentence = f"{recall.strip()} {sentence}" if first else sentence + recall
    return reply(
        sentence,
        method=METHOD,
        confidence=confidence,
        fields={"product": name or (codes[0].text if codes else None), "verdict": verdict, "authentic": authentic},
        evidence=evidence,
        findings=facts,
        number_valid=None if not codes or any(c.ok is None for c in codes) else all(c.ok for c in codes),
        recalled=any(n["by_number"] for n in notices),
        recall_notices=notices[:10],
        codes=[{"kind": c.kind, "number": c.text, "check_digit_ok": c.ok, "detail": c.detail} for c in codes],
        limitations=[
            "A wrong check digit can also be a typing mistake: read the number again from the product.",
            "A correct number does not prove that a product is genuine.",
            "Brand serial numbers follow private rules that are not published, so they are not checked.",
            "Recalls are those of the US CPSC and FDA.",
        ],
    )
