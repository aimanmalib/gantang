"""What a question about several CVEs says itself: the words and figures beside each id, and the order it asks for."""

import re

from teras.kerentanan import CVE

CUT = re.compile(r"[;\n]|(?<!\d:)(?<=[.?!:])\s+(?=[-*•(]?\s*[A-Z])|\s[-*•]\s+(?=CVE)")
LINK = re.compile(r"^[\s,/&|()\[\].:*•-]*(?:and|or|then|vs\.?|versus|plus)?[\s,/&|()\[\].:*•-]*$", re.I)
# What an order can go by, with the words that name it; a figure right behind the word makes it a fact about one CVE and no rule.
RULES = {
    "exposure": re.compile(r"\b(?:internet|public|external(?:ly)?)[- ]facing\b|\binternet[- ]exposed\b|\bexposed\b|\bexposure\b", re.I),
    "exploited": re.compile(r"\bKEV\b|\bknown[- ]exploited\b|\bactively[- ]exploited\b|\bexploited in the wild\b|\bknown exploitation\b|\bactive exploitation\b", re.I),
    "epss": re.compile(r"\bEPSS\b|\b(?:probability|likelihood|chance) of (?:being )?exploit\w*|\bexploit(?:ation)? (?:probability|likelihood)\b", re.I),
    "cvss": re.compile(r"\bCVSS\b|\bbase scores?\b|\bseverity\b", re.I),
}
FIGURE = re.compile(r"^(?:\s*v?[234]\.\d)?(?:\s+(?:base|score|of|is|probability))*\s*[:=(]?\s*\d")
LEADS = re.compile(r"\b(?:by|then)\s+(?:(?!(?:on|in|at|for)\b)[\w-]+\s+){0,4}$", re.I)
SETS = re.compile(r"\b(?:based on|using|first|ties?|tie-?break\w*)\b[\s:,(]*(?:(?:the|any|all|highest|on|with)\s+){0,2}$", re.I)   # not in a question
FOLLOWS = re.compile(r"^[^.;?]{0,40}\b(?:first|before|ahead|precedence|then|over|outranks?|on top)\b", re.I)
AGAINST = re.compile(r"\b(?:not|ignor\w+|regardless of|instead of|rather than|without|never|than)\s+(?:\w+\s+){0,2}$", re.I)
RISING = re.compile(r"\b(?:lowest|ascending|least)\b", re.I)
GIVEN_SCORE = re.compile(r"\bCVSS(?:\s*v?[234]\.[01])?(?:\s+(?:base|score|of|is|rating))*\s*[:=]?\s*(\d{1,2}(?:\.\d)?)(?![\d.]|\s*%)", re.I)
GIVEN_EPSS = re.compile(r"\bEPSS(?:\s+(?:score|probability|of|is))*\s*[:=]?\s*(\d{1,3}(?:\.\d+)?|\.\d+)\s*(%|percent)?", re.I)
EXPLOITED = re.compile(r"\b(?:actively|being|known(?:\s+to\s+be)?|widely)\s+exploited\b|\b(?:in|on)\s+(?:the\s+)?(?:CISA\s+)?KEV\b|\bexploited\s+in\s+the\s+wild\b", re.I)
UNEXPLOITED = re.compile(r"\b(?:not|no|never|isn't|without)\b[^.;,]{0,25}\b(?:exploit\w*|KEV)\b", re.I)
PRODUCT = re.compile(r"\b(?:CVSS|EPSS)\b(?:\s+(?:base\s+)?(?:score|probability))?\s*(?:multiplied\s+(?:by|with)|times|[x×*])\s*(?:the\s+)?(?:CVSS|EPSS)\b"
                     r"|\bproduct of (?:the\s+)?(?:CVSS|EPSS)\b[^.;?]{0,30}\b(?:CVSS|EPSS)\b", re.I)
RULE_WORDS = {"product": ("CVSS x EPSS from high to low", "CVSS x EPSS from low to high"),
              "exposure": ("internet-facing systems first", "systems that are not exposed first"),
              "exploited": ("known exploited ones first", "ones without known exploitation first"),
              "epss": ("EPSS from high to low", "EPSS from low to high"), "cvss": ("CVSS base score from high to low", "CVSS base score from low to high")}


def beside(text, cves):
    """({cve: the words that belong to it}, the rest of the text). Ids that are only listed one after the other share the words behind the last."""
    held, rest, start = {}, [], 0
    for cut in [*CUT.finditer(text), None]:
        clause, start = text[start:cut.start() if cut else len(text)], cut.end() if cut else 0
        found = list(CVE.finditer(clause))
        if not found:
            rest.append(clause)
        elif len(found) == 1:
            name = f"CVE-{found[0][1]}-{found[0][2]}"
            held[name] = f"{held.get(name, '')} {clause}"
        else:
            rest.append(clause[:found[0].start()])
            waiting = []
            for this, following in zip(found, [*found[1:], None], strict=True):
                words = clause[this.end():following.start() if following else len(clause)]
                waiting.append(f"CVE-{this[1]}-{this[2]}")
                if following and LINK.match(words):
                    continue
                for name in waiting:
                    held[name] = f"{held.get(name, '')} {words}"
                waiting = []
    return {name: words for name, words in held.items() if name in cves}, "; ".join(rest)


def wanted(text):
    """[(what, rising)] in the order the question sets ("internet-facing first, then CVSS"), or [] when it sets none."""
    plain, found = CVE.sub(" ", text), []
    if (both := PRODUCT.search(plain)) and not AGAINST.search(plain[:both.start()]):
        return [("product", bool(RISING.search(plain[both.end():both.end() + 25])))]
    for match in re.finditer(r"[^;\n?]+?(?:[;\n?]|(?<!\d)\.(?=\s|$)|\.(?=\s+[A-Z])|$)", plain):
        clause = match.group()
        asks = clause.endswith("?")
        for what, words in RULES.items():
            for hit in words.finditer(clause):
                before, after = clause[max(0, hit.start() - 60):hit.start()], clause[hit.end():hit.end() + 60]
                sets = LEADS.search(before) or not asks and (SETS.search(before) or FOLLOWS.match(after))
                if FIGURE.match(after) or AGAINST.search(before) or not sets:
                    continue
                found.append((match.start() + hit.start(), what, bool(RISING.search(after[:25]) or RISING.search(before[-25:]))))
    order = {}
    for _, what, rising in sorted(found):
        order.setdefault(what, rising)
    return list(order.items())


def stated(text):
    """(score, exploit probability, whether it is said to be exploited) as the text gives them; a figure outside its scale is dropped."""
    score, chance = GIVEN_SCORE.search(text), GIVEN_EPSS.search(text)
    score = float(score[1]) if score else None
    chance = float(chance[1]) / (100 if chance[2] or float(chance[1]) > 1 else 1) if chance else None
    return (None if score is not None and score > 10 else score, None if chance is not None and chance > 1 else chance,
            bool(EXPLOITED.search(text) and not UNEXPLOITED.search(text)))


def filled(all_found, words, ordered=False):
    """The ids whose record lacks a score, completed with the figures the question gives beside them. When it sets an order and gives both figures
    for every id, those are the figures to order by."""
    used, told = [], {found.cve: stated(words.get(found.cve, "")) for found in all_found}
    if ordered and all(None not in figures[:2] for figures in told.values()):
        for found in all_found:
            (found.score, found.epss, known), found.scorer = told[found.cve], "given in the question"
            found.version, found.percentile, found.said_exploited = None, None, known or bool(found.kev)
        return list(told)
    for found in all_found:
        score, chance, known = stated(words.get(found.cve, ""))
        if found.score is None and not found.kev and (score is not None or chance is not None):
            found.score, found.scorer = score, "given in the question"
            found.epss, found.said_exploited = chance if found.epss is None else found.epss, known
            used.append(found.cve)
    return used


def product(found):
    return None if None in (found.score, found.epss) else found.score * found.epss


def in_order(rows, rule, moves):
    """The answer for several CVEs in the order the question sets: each with the figures that decide, then the rule."""
    said, multiplied = [], "product" in dict(rule)
    for number, (found, _, _) in enumerate(rows, 1):
        facts_shown = [moves[found.cve][1], f"CVSS {found.score:.1f}" if found.score is not None else "no CVSS score",
                       f"EPSS {found.epss:.{2 if multiplied else 1}%}" if found.epss is not None and (multiplied or "epss" in dict(rule)) else None,
                       f"product {product(found):.4g}" if multiplied and product(found) is not None else None,
                       "known exploited" if found.kev or found.said_exploited else None]
        said.append(f"{number}. {found.cve} ({', '.join(filter(None, facts_shown))})")
    return f"Fix in this order: {'; '.join(said)}. The order is the one you set: {', then '.join(RULE_WORDS[what][rising] for what, rising in rule)}."


def beside_note(move):
    return f", moved {'up' if move[0] < 0 else 'down'} for its asset ({move[1]})" if move[0] else ""
