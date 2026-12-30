"""The legal identity of a company (legal name, registry number, jurisdiction, status, address, LEI) beside its profile, read from the LEI record by the register service."""
import re

from teras import katalog, syarikat

ASKED = re.compile(r"\blegal\s+(?:entity|name|title|address|identifiers?|form|status)\b"
                   r"|\bofficial\s+(?:legal|registered)\b|\bregistered\s+(?:legal|name|office|address|entity)\b"
                   r"|\bregistration\s+(?:id\w*|numbers?|status|no\.?)|\bregist(?:ry|ration)\s+identifiers?\b|\bcountry\s+of\s+registration\b|\bjurisdiction\b"
                   r"|\bLEI\b|\blegal\s+entity\s+identifier\b|\bcompany\s+(?:number|registration)\b", re.I)


def lei_of(ask):
    """The LEI that stands for the company, or None. Its check digits must hold."""
    kind, value = syarikat.identifier(ask.get("company") or ask.question)
    return value if kind == "lei" else None


def without_form(name):
    """"Atlas Air Inc." as "Atlas Air", or None when nothing is left or nothing was taken."""
    words = name.replace(",", " ").split()
    ends = {word.replace(".", "").lower() for word in syarikat.settings()["suffixes"]}
    short = list(words)
    while len(short) > 1 and short[-1].replace(".", "").lower() in ends:
        short.pop()
    return " ".join(short) if short != words else None


async def record(ask, client, name, country=""):
    """The reply of the register service for this company, or None when it holds no record of it, or several and nothing that tells them apart: a namesake is
    worse than none."""
    held = katalog.live().get("company-register")
    if not held:
        return None
    body = await held.module.answer(katalog.Ask(ask.question, {"company": name} | ({"jurisdiction": country} if country else {}), held.entry["options"]), client)
    return body if body.get("active") is not None and not body.get("namesakes") else None


def told(body, country):
    """"legal name ENEL - SPA, registration number 00811720580, Italy, active, registered address ..., headquarters ..., LEI ..."."""
    parts = [f"legal name {body['legal_name']}", f"registration number {body['registration_id']}" if body["registration_id"] != body.get("lei") else "",
             country(body.get("jurisdiction")), "active" if body["active"] else "not active",
             f"registered address {body['registered_address']}" if body.get("registered_address") else "",
             f"headquarters {body['headquarters_address']}" if body.get("headquarters_address") not in (None, body.get("registered_address")) else "",
             f"LEI {body['lei']}" if body.get("lei") else ""]
    return ", ".join(filter(None, parts))
