"""Vulnerability triage: how soon a CVE has to be fixed, from known exploitation, exploit probability, CVSS and the asset it sits on."""

import datetime as dt
import re

from teras import kerentanan, susunan, tarikh
from teras.arah import asked
from teras.balasan import missing, reply
from teras.klien import SourceDown

VERSION = "1.3.0"
METHOD = (
    "cvss_base_score is the NVD's own CVSS v3.1 base score (v3.0, v4.0 or v2.0 only when there is no v3.1; the CVE record when the NVD has none). Priority: P1 = in the CISA "
    "catalogue of known exploited vulnerabilities, or EPSS of 0.5 or more with CVSS of 7 or more; P2 = CVSS of 9 or more, or EPSS of 0.1 or more with CVSS of 7 or more; "
    "P3 = CVSS of 7 or more, or EPSS of 0.1 or more; P4 = the rest. An exposed or critical asset named in the question moves it one step up, an isolated or test one step "
    "down (a known exploited one never below P2); with several CVEs each one gets the asset named beside it. Several CVEs are put in the order the question sets "
    "(exposure, known exploitation, EPSS, CVSS, CVSS x EPSS), else by priority, then EPSS, then CVSS. Figures the question gives for a CVE count where the "
    "registers have none, and for the order it sets when it gives score and EPSS for every CVE. The "
    "answer gives the base score first, then the priority; a question for the score alone "
    "gets the score, and the priority stands in the fields. Without a CVE id the same table is applied to the figures in the question."
)
WHY_DISTINCT = "Ranks by evidence of exploitation first and score second, shows each of the four inputs, and adjusts for the asset the question names."
EXAMPLE = "How urgent is CVE-2021-44228 on an internet-facing server?"
STEPS = ["P1", "P2", "P3", "P4"]
PUBLIC_EXPLOIT = re.compile(r"(?<!no )(?<!without )(?<!without a )\b(?:(?:public|published|working)\s+(?:exploit|poc|proof)"
                            r"|exploit(?:\s+code)?\s+(?:is\s+)?(?:publicly\s+)?(?:available|public))\b", re.I)
SCORE = re.compile(r"\bCVSS\b|\bbase score\b|\bseverity (?:score|rating)\b", re.I)
URGENCY = re.compile(r"\bhow\s+(?:soon|quickly|fast)\b|\burgen(?:t|tly|cy)\b|\b(?:what|which|and|its)\s+(?:\w+\s+)?priority\b"
                     r"|\bpriority\s*(?:\?|please|and|should)|\bprioriti[sz]e\b|\bfirst\b|\bshould\s+(?:we|i|it|this)\b|\bwait\b|\bexploited\b", re.I)
LISTED = re.compile(r"\bKEV\b|\bknown[\s-]exploited\b|\bCISA\b", re.I)
IN_USE = re.compile(r"\bexploited\b(?!\s+vulnerabilit)", re.I)
CHANCE = re.compile(r"\bEPSS\b|\b(?:probability|chance|likelihood|how likely)\b[^?]{0,60}\bexploit\w*", re.I)
EXPLOITATION = re.compile(r"\b(?:known|active|observed|recorded)\s+exploitation\b|\bexploitation\s+(?:status|in the wild)\b", re.I)
DUE = re.compile(r"\b(?:due date|deadline|by (?:when|what date|which date))\b", re.I)
RANKING = re.compile(r"\bhow\s+(?:soon|quickly|fast)\b|\burgen\w*|\bpriorit\w*|\bfirst\b|\bwait\b", re.I)
MEANING = {"P1": "fix now", "P2": "fix next", "P3": "fix in the normal patch cycle", "P4": "low priority"}


def step(found, rule):
    """Priority before the asset is looked at, and the reason; None when nothing is known to rank by."""
    score, chance = found.score, found.epss
    if found.kev:
        return 0, f"it is on the CISA list of known exploited vulnerabilities since {found.kev['dateAdded']}"
    if found.said_exploited:
        return 0, "the question says it is being exploited"
    if score is None and chance is None:
        return None, "no score is published"
    serious, chance = score is not None and score >= rule["cvss_high"], chance or 0
    if serious and chance >= rule["epss_high"]:
        return 0, f"exploitation is likely (EPSS {chance:.1%}) and the score is high"
    if score is not None and score >= rule["cvss_critical"]:
        return 1, "the score is critical, without a record of exploitation"
    if serious and chance >= rule["epss_raised"]:
        return 1, f"the score is high and exploitation is possible (EPSS {chance:.1%})"
    if serious or chance >= rule["epss_raised"]:
        return 2, "the score is high, but exploitation is unlikely" if serious else f"the score is moderate, but exploitation is possible (EPSS {chance:.1%})"
    return 3, "neither the score nor the exploit probability is high"


def asset(text, rule):
    """(-1, words) for an exposed or critical asset, (1, words) for a shielded one, (0, None) when neither or both are named."""
    low = text.lower()
    shielded = next((word for word in rule["shielded"] if re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", low)), None)
    rest = low.replace(shielded, " ") if shielded else low
    exposed = next(
        (
            word
            for word in rule["exposed"]
            if (hit := re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", rest)) and not re.search(r"\b(?:not|non|no)[\s-]+(?:\w+\s+)?$", rest[: hit.start()])
        ),
        None,
    )
    if bool(exposed) == bool(shielded):
        return 0, None
    return (-1, exposed) if exposed else (1, shielded)


def placed(found, move, rule):
    base, why = step(found, rule)
    if base is None:
        return None, why
    return STEPS[min(max(base + move, 0), 3)], why  # one step at most, so a known exploited one stays at P2 or above


def severity(score):
    return "none" if score == 0 else "low" if score < 4 else "medium" if score < 7 else "high" if score < 9 else "critical"


def facts(found):
    version = f" v{found.version}" if found.version else ""
    parts = [f"CVSS{version} base score {found.score:g} ({severity(found.score)}, {found.scorer})" if found.score is not None else "no CVSS score published yet"]
    if found.epss is not None:
        rank = f"percentile {found.percentile * 100:.1f}" if found.percentile is not None else "given in the question"
        parts.append(f"EPSS {found.epss:.2%} chance of exploitation in the next 30 days ({rank})")
    elif "EPSS" not in found.down:
        parts.append("no EPSS score")
    if found.kev:
        parts.append("known to be exploited (CISA KEV" + (", used in ransomware campaigns)" if found.kev.get("knownRansomwareCampaignUse") == "Known" else ")"))
    elif found.kev_read:
        parts.append("not on the CISA KEV list")
    return ", ".join(parts)


def as_given(text, rule):
    """An answer by the same table from figures the question gives without a CVE id; None when it gives neither a score nor an exploit probability."""
    score, chance, known = susunan.stated(text)
    if score is None and chance is None:
        return None
    move, words = asset(text, rule)
    found = kerentanan.Finding("the vulnerability", score=score, epss=chance)
    base, why = (0, "the question says it is being exploited") if known else step(found, rule)
    if base and base > 1 and PUBLIC_EXPLOIT.search(text):
        base, why = base - 1, "the question says an exploit is public, which puts it one step higher"
    priority = STEPS[min(max(base + move, 0), 3)]
    note = f", moved {'up' if move < 0 else 'down'} for the asset ({words})" if move and priority != STEPS[base] else ""
    used = ", ".join(filter(None, [f"CVSS {score:g} ({severity(score)})" if score is not None else "", f"EPSS {chance:.2%}" if chance is not None else ""]))
    return reply(f"{priority}, {MEANING[priority]} (within {rule['due_days'][priority]} days), because {why}{note}. Figures used, as given in the question: {used}.",
                 verdict=priority, method=METHOD, confidence="single" if score is not None and chance is not None else "partial", fields={"cvss_base_score": score},
                 priority=priority, limitations=["No CVE id was given, so the score, the exploit probability and the CISA list were not looked up."])


def one_fact(question, rows, today):
    """The first sentence for a question about one register: the CISA catalogue, its due date or the EPSS figure. Empty when the triage itself is asked."""
    put, said = asked(question) or question, []
    if SCORE.search(put) or RANKING.search(put) and not DUE.search(put):
        return ""
    day = next((day for _, day in tarikh.dates(put, today) if day < today - dt.timedelta(days=2)), None)   # the registers are a day or two behind
    for found in rows:
        if DUE.search(put) and LISTED.search(put):
            said.append(f"{found.kev['dueDate']} is CISA's due date for {found.cve}." if found.kev and found.kev.get("dueDate") else
                        f"There is no CISA due date for {found.cve}: it is not in the catalogue of known exploited vulnerabilities." if found.kev_read else
                        f"CISA's due date for {found.cve} cannot be told now: the catalogue did not answer.")
        elif CHANCE.search(put) and day:
            said.append(f"The EPSS figure of {found.cve} on {day} cannot be told: only the current one is read.")
        elif CHANCE.search(put):
            said.append(f"The EPSS chance that {found.cve} is exploited in the next 30 days is {found.epss:.2%} (percentile {found.percentile * 100:.1f}, {found.epss_day})."
                        if found.epss is not None else
                        f"The EPSS figure of {found.cve} cannot be told: {'EPSS did not answer' if 'EPSS' in found.down else 'EPSS has none for it'}.")
        elif LISTED.search(put) or IN_USE.search(put):
            yes, no = ("Yes, ", "No, ") if re.match(r"\W*(?:is|are|was|were|has|have|does|do|did)\b", put, re.I) and len(rows) == 1 else ("", "")
            if not found.kev_read:
                said.append(f"It cannot be told now whether {found.cve} is in the CISA catalogue of known exploited vulnerabilities: the catalogue did not answer.")
            elif found.kev and day and str(day) < found.kev["dateAdded"]:
                said.append(f"{no}{found.cve} was not yet in the CISA catalogue of known exploited vulnerabilities on {day}: it was added on {found.kev['dateAdded']}.")
            elif found.kev:
                said.append(f"{yes}{found.cve} is in the CISA catalogue of known exploited vulnerabilities, added on {found.kev['dateAdded']}.")
            elif LISTED.search(put):
                said.append(f"{no}{found.cve} is not in the CISA catalogue of known exploited vulnerabilities.")
            else:
                said.append(f"No exploitation of {found.cve} is on record in the CISA catalogue of known exploited vulnerabilities, which does not hold every case.")
    return " ".join(said) + " " if said else ""


def known_line(found):
    """Whether the CVE is known to be exploited, in one sentence, for a question that asks it beside the score."""
    if not found.kev_read:
        return "The CISA catalogue of known exploited vulnerabilities did not answer."
    if not found.kev:
        return "It is not in the CISA catalogue of known exploited vulnerabilities."
    used = " and used in ransomware campaigns" if found.kev.get("knownRansomwareCampaignUse") == "Known" else ""
    return f"It is known to be exploited{used}: in the CISA catalogue since {found.kev['dateAdded']}."


def order(row):
    found, priority, _ = row
    return STEPS.index(priority) if priority else 9, -(found.epss or 0), -(found.score or 0), found.cve


def by_rule(rule, moves):
    """The sorting key for the order a question sets; what it leaves open goes by the usual order."""
    def key(row):
        found = row[0]
        have = {"exposure": moves[found.cve][0], "exploited": -bool(found.kev or found.said_exploited),
                "epss": None if found.epss is None else -found.epss, "cvss": None if found.score is None else -found.score,
                "product": None if susunan.product(found) is None else -susunan.product(found)}
        return [(have[what] is None, 0 if have[what] is None else -have[what] if rising else have[what]) for what, rising in rule], order(row)
    return key


def about(found):
    first = re.split(r"(?<=[a-z)]\.)\s", found.about)[0]
    return f" {first if len(first) <= 220 else first[:217] + '...'}" if first else ""


async def answer(ask, client):
    rule, text = ask.options, f"{ask.get('cve_id')} {ask.question}"
    cves = kerentanan.named(text)
    if not cves and (body := as_given(ask.question, rule)):
        return body
    if not cves:
        return missing(["the cve_id (such as CVE-2021-44228)"], EXAMPLE, METHOD)
    cves, left_out = cves[: rule["max_cves"]], cves[rule["max_cves"] :]
    all_found = await kerentanan.look_up(client, cves)
    if all(found.known is None and not found.kev for found in all_found) and all("NVD" in found.down for found in all_found):
        raise SourceDown("neither the NVD nor the CVE Program answered")
    words_beside, rest = susunan.beside(ask.question, cves) if len(cves) > 1 else ({}, ask.question)
    wanted = susunan.wanted(ask.question) if len(cves) > 1 else []
    given = susunan.filled(all_found, words_beside or {cves[0]: ask.question}, bool(wanted))
    own = {cve: asset(words, rule) for cve, words in words_beside.items()}
    shared = asset(rest, rule) if not any(move for move, _ in own.values()) else (0, None)
    moves = {cve: own[cve] if own.get(cve, (0, None))[0] else shared for cve in cves}
    rows = sorted(((found, *placed(found, moves[found.cve][0], rule)) for found in all_found), key=by_rule(wanted, moves) if wanted else order)
    top, priority, why = rows[0]
    move, words = moves[top.cve]
    same = len(set(moves.values())) == 1
    unknown = [found.cve for found in all_found if found.known is False and not found.kev]
    if len(rows) == 1 and unknown and not given:
        return reply(
            f"{top.cve} is not in the NVD or in the CVE list: it is not published, or the number is wrong. No priority is given.",
            verdict="not_found",
            method=METHOD,
            confidence="single",
            fields={"cvss_base_score": None},
            evidence=[reading.evidence() for reading in top.readings],
            limitations=["A reserved CVE number has no public record until its details are published."],
        )
    base, _ = step(top, rule)
    note = f", moved {'up' if move < 0 else 'down'} for the asset ({words})" if move and same and (len(rows) > 1 or priority != STEPS[base or 0]) else ""
    if len(rows) == 1:
        lead = f"{top.cve}: {priority}, {MEANING[priority]} (within {rule['due_days'][priority]} days)" if priority else f"{top.cve} cannot be ranked yet"
        first = f"The CVSS{' v' + top.version if top.version else ''} base score of {top.cve} is {top.score:.1f} ({severity(top.score)}). " if top.score is not None else ""
        body = f"{first}{lead}, because {why}{note}. {facts(top)[0].upper()}{facts(top)[1:]}.{about(top)}"
    elif wanted:
        body = susunan.in_order(rows, wanted, moves)
        note = ""
    else:
        beside = {cve: "" if same else susunan.beside_note(move) for cve, move in moves.items()}
        body = f"Fix in this order: {', '.join(found.cve for found, _, _ in rows)}. " + " ".join(
            f"{number}. {found.cve}: {place + ', ' + MEANING[place] if place else 'not ranked'}, because {reason}{beside[found.cve]}; {facts(found)}."
            for number, (found, place, reason) in enumerate(rows, 1)
        )
        body += f" Every priority was{note[1:]}." if note else ""
    if top.kev and top.kev.get("requiredAction") and not wanted:
        body += f" CISA's due date for US agencies: {top.kev['dueDate']}."
    if left_out:
        body += f" Not looked up: {', '.join(left_out)}; at most {rule['max_cves']} are read at once."
    down = sorted({name for found in all_found for name in found.down})
    if down:
        body += f" Not read, because it did not answer: {', '.join(down)}."
    if unknown and len(rows) > 1:
        body += f" Not in the NVD or the CVE list: {', '.join(unknown)}."
    if given and not wanted:
        body += f" Figures as given in the question, not looked up: {', '.join(given)}."
    extra = []
    if len(rows) == 1 and first and SCORE.search(ask.question) and not URGENCY.search(asked(ask.question) or ask.question):
        beside = known_line(top) if LISTED.search(ask.question) or EXPLOITATION.search(ask.question) else ""
        body, extra = f"{first.strip()} {beside}".strip(), [body.removeprefix(first)]   # only the score was asked: the triage stands beside the answer (D59)
    fact = one_fact(ask.question, [found for found, _, _ in rows if found.known is not False or found.kev], client.now().date())
    body = fact + body
    evidence = {reading.url: reading.evidence() for found in all_found for reading in found.readings}
    unsure = "cannot be told" in fact or down or left_out or unknown or given or priority is None
    return reply(
        body,
        verdict=priority or "not_ranked",
        method=METHOD,
        confidence="partial" if unsure else "agreed" if len(evidence) > 2 else "single",
        fields={"cvss_base_score": top.score},
        priority=priority,
        fix_within_days=rule["due_days"].get(priority),
        asset=words,
        order=[found.cve for found, _, _ in rows],
        order_asked=[what for what, _ in wanted],
        ranking=[
            {
                "cve_id": found.cve,
                "priority": place,
                "asset": moves[found.cve][1],
                "cvss_base_score": found.score,
                "cvss_version": found.version,
                "vector": found.vector,
                "scored_by": found.scorer,
                "epss": found.epss,
                "epss_date": found.epss_day,
                "known_exploited": bool(found.kev) if found.kev_read else None,
            }
            for found, place, _ in rows
        ],
        evidence=list(evidence.values()),
        limitations=[
            *extra,
            "This product uses the NVD API but is not endorsed or certified by the NVD.",
            "The days to fix are this service's own table, not a legal deadline.",
            "Whether your version is affected is not checked.",
        ],
    )
