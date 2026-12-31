"""Is a web address or API answering now: HTTP status, response time and whether the body is JSON, measured by this server."""
import re
import statistics
from dataclasses import replace
from urllib.parse import urlsplit

from teras import cubaan, hadmasa, halaman, katalog, lalu, namadomain, pemantau, turunatas
from teras.arah import led, only_first, plain_lead
from teras.balasan import missing, refused, reply
from teras.pagar import Unresolved

VERSION = "1.4.0"
METHOD = ("Up to three GET requests, one after another, to the address named (public addresses, ports 80 and 443, at most 3 redirects and 1 MB). "
          "Healthy = every try ended with a status from 200 to 399. A 4xx means that the server is up and refuses or does not know this address; a 5xx, a "
          "timeout or a failed connection means down. The response time is the median from the first byte sent to the body read, name lookup, TLS and "
          "redirects included. Measured from one location. Uptime over a period comes from the figures in the question (1 - downtime / period, or 1 - failed / "
          "all checks) or from the incident history of a public status page. "
          "A monitor log in the question (servers that share a service, a rule about how many regions must fail, probes per place) is worked out by its own rule; "
          "a check described with its reply time and the monitor's timeout is judged by those two.")
WHY_DISTINCT = "Makes the requests at the moment of the question and reports each try, the status, the median time and the shape of the JSON body."
EXAMPLE = "Is https://api.github.com up right now?"
URL = re.compile(r"\bhttps?://[^\s<>\"'`]+", re.I)
LITERAL = re.compile(r"(?<![\w.:])\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?:/\S*)?(?![\w]|\.\d)")
WANTED = re.compile(r"\b(?:return\w*|respond\w*(?: with)?|status(?: code)?(?: of)?|give\w*)\s+(?:an?\s+)?(?:http\s+)?(?:status\s+)?(?:code\s+)?([1-5]\d\d)\b"
                    r"(?!\s*(?:ms|milli))", re.I)
COUNTS = {word: number for number, word in enumerate("half one two three four five six seven eight nine ten".split())} | {"half": 0.5, "a": 1, "an": 1}
LENGTH = rf"\s+(\d+(?:\.\d+)?|{'|'.join(COUNTS)})(?:\s+an?\b)?\s*(ms|milliseconds?|s|seconds?)\b"
OVER = re.compile(rf"(?<!\bno )(?<!\bnot )\b(?:over|above|more than|longer than|slower than|exceed\w*){LENGTH}", re.I)
WITHIN = re.compile(rf"\b(?:under|below|within|(?<!no )(?<!not )less than|faster than|quicker than|at most|(?:no|not) (?:more|longer|slower) than){LENGTH}", re.I)
NOW = re.compile(r"\b(?:now|currently|at the moment)\b", re.I)
JSON = re.compile(r"\bjson\b", re.I)
UPTIME = re.compile(r"\b(?:up-?time|downtime|down|availability|outages?|failed|failures?)\b", re.I)
HISTORY = re.compile(r"\b(?:last|past|previous|yesterday|over the|this (?:week|month|year)|historical|history|uptime (?:percentage|for))\b", re.I)
TIMED = re.compile(r"\b(?:how (?:fast|slow|quick\w*|long)|response times?|respond\w* time|latency|speed|slow\w*|fast\w*|quick\w*|milliseconds?|ms)\b", re.I)
WORDS = {301: "Moved", 302: "Found", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
         429: "Too Many Requests", 500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout"}
FAILED = {"timeout": "it did not answer in time", "tls": "its TLS certificate or handshake failed", "connection": "the connection failed"}


def subject(text, services):
    """The address to ask: a link, a domain (with its path), an IP address, or a service listed by name."""
    if found := URL.search(text):
        return found.group().rstrip(".,;:!?)]}")
    if found := namadomain.DOMAIN.search(text):
        path = re.match(r"(?::\d{1,5})?/[^\s<>\"'`]*", text[found.end():])
        return "https://" + found.group().rstrip(".") + (path.group().rstrip(".,;:!?)]}") if path else "")
    if found := LITERAL.search(text) or re.search(r"\blocalhost\b(?::\d+)?\S*", text, re.I):
        return "http://" + found.group()
    for name, address in services.items():
        if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-]|\.\w)", text, re.I):
            return address
    return ""


def others(text, url):
    """The other links a question names, by host and path."""
    return [found for found in dict.fromkeys(match.group().rstrip(".,;:!?)]}") for match in URL.finditer(text)) if found.rstrip("/") != url.rstrip("/")]


def milliseconds(match):
    return float(COUNTS.get(match[1].lower(), 0) or match[1]) * (1 if match[2].lower().startswith("m") else 1000)


def limit(match):
    """The limit as the question writes it: "half a second"."""
    return match.string[match.start(1):match.end()]


def failed(place, url, reason, tries, notes):
    return reply(f"No, {place} is down: {reason}" + (f" in {tries} of {tries} tries" if tries > 1 else "") + ".", verdict="down", method=METHOD, confidence="single",
                 fields={"up": False, "healthy": False, "status_code": None, "latency_ms": None, "json_valid": None}, url=url, checks=tries, locations=1,
                 limitations=[*notes, "Measured from one location; a network fault between this server and the host looks the same."])


def allowed(question):
    if not (held := cubaan.allowance(question)):
        return None
    most, checks, target = held
    return reply(f"At most {most:,} of {checks:,} checks may fail to stay at {cubaan.show(target)}%.", value=most, unit="checks", method=METHOD, confidence="computed",
                 fields=dict.fromkeys(("up", "healthy", "status_code", "latency_ms", "json_valid")), checks=checks, sla_target_pct=float(target),
                 limitations=["Worked out from the counts in the question; no address was asked."])


def checked(question):
    """The reply for a question that counts its own checks and the failed ones; None for any other. Nothing is requested for it."""
    if NOW.search(question) and namadomain.DOMAIN.search(question):   # the address itself is asked about, at this moment
        return None
    if not (held := cubaan.availability(question)):
        return allowed(question)
    unread = [f"Not used: the number{'s' * (len(held['unread']) > 1)} {', '.join(held['unread'][:5])} in the question."] if held["unread"] else []
    return reply(held["sentence"], value=float(round(held["uptime"], 6)), unit="percent", method=METHOD, confidence="unplaced" if unread else "computed",
                 fields=dict.fromkeys(("up", "healthy", "status_code", "latency_ms", "json_valid")), uptime_pct=float(round(held["uptime"], 6)),
                 sla_target_pct=None if held["target"] is None else float(held["target"]), compliant=held["met"], checks=held["checks"], failed_checks=held["failed"],
                 limitations=[*unread, *(f"{note}." for note in held["notes"]), "Worked out from the counts in the question; no address was asked."])


async def uptime(ask, client):
    """The uptime that the question's own figures give, or that a public status page gives for a past period; None when there is neither."""
    if not UPTIME.search(ask.question):
        return None
    held = katalog.live().get("sla-math")
    body = await held.module.answer(replace(ask, params={}, options=held.entry["options"]), client) if held else {}
    if body.get("uptime_pct") is None:
        return None
    return body | {"up": None, "healthy": None, "status_code": None, "latency_ms": None, "json_valid": None}


def logged(question):
    """The reply for a monitor log that stands in the question, with the rule it gives; None for any other question. Nothing is requested for it."""
    if not (held := pemantau.read(question)):
        return None
    sentence, up, target, met = held
    return reply(led(question, sentence), value=float(round(up, 6)), unit="percent", method=METHOD, confidence="computed",
                 fields=dict.fromkeys(("up", "healthy", "status_code", "latency_ms", "json_valid")), uptime_pct=float(round(up, 6)),
                 sla_target_pct=None if target is None else float(target), compliant=met,
                 limitations=["Worked out from the log in the question; no address was asked."])


def described(question):
    """The reply for a check that the question describes with its time and the monitor's timeout; None for any other. Nothing is requested for it."""
    if namadomain.DOMAIN.search(question) and NOW.search(question) or not (held := hadmasa.read(question)):
        return None
    sentence, up, code, took = held
    return reply(sentence, verdict="up" if up else "timeout" if (code or 200) < 500 else "down", method=METHOD, confidence="computed",
                 fields={"up": up, "healthy": up and (code or 500) < 400, "status_code": code, "latency_ms": took, "json_valid": None},
                 limitations=["Worked out from the check described in the question; no address was asked."])


def summed(question):
    """The reply for a stated downtime over a stated number of days; None for any other question."""
    if NOW.search(question) and namadomain.DOMAIN.search(question) or not (held := turunatas.read(question)):
        return None
    return reply(led(question, held.text), value=float(round(held.value, 6)), unit="percent", method=METHOD, confidence="computed",
                 fields=dict.fromkeys(("up", "healthy", "status_code", "latency_ms", "json_valid")), uptime_pct=float(round(held.value, 6)), sla_target_pct=float(held.target),
                 compliant=held.kept, **held.parts, limitations=["Worked out from the figures in the question; no address was asked."])


async def answer(ask, client):
    if told := logged(ask.question) or described(ask.question) or summed(ask.question):
        return told
    if pemantau.half_read(ask.question):
        return missing(["for every place the number of checks and the number that failed"], EXAMPLE, METHOD)
    if counted := checked(ask.question):
        return counted
    pages = held.entry["options"]["status_pages"] if (held := katalog.live().get("sla-math")) else {}
    if told := await halaman.incidents(ask.question, client, pages, METHOD):
        return told | {"answer": plain_lead(told["answer"])} if re.match(r"\W*(?:what|which|how|when|list|show)\b", ask.question, re.I) else told
    url = subject(ask.question, ask.options["services"])
    day = lalu.asked(ask.question, client.now())
    if (not url or "://" not in ask.question) and (not url or HISTORY.search(ask.question) or day) and (counted := await uptime(ask, client)):
        return counted
    if not url:
        return missing(["the address (URL or domain) to check"], EXAMPLE, METHOD)
    host = (urlsplit(url).hostname or "") if "[" not in url or "]" in url else ""
    if not host:
        return missing(["a valid address (URL or domain) to check"], EXAMPLE, METHOD)
    if host.rsplit(".", 1)[-1].lower() in ask.options["never_suffixes"]:
        return failed(url, url, f"the ending .{host.rsplit('.', 1)[-1].lower()} is reserved by RFC 6761 and never resolves in DNS", 1, ["No connection was tried."])
    if host == "localhost" or host.rsplit(".", 1)[-1].lower() in ask.options["inside_suffixes"]:
        return refused(f"{host} is not a public internet name", METHOD)
    notes = ["This is one measurement now, not a record of past uptime."] if HISTORY.search(ask.question) or day else []
    left = others(ask.question, url)
    notes = [*only_first(host, left), *notes]
    rule, past = ask.options, bool(HISTORY.search(ask.question) or day)
    place = url if len(url) <= rule["address_shown_max"] else host
    try:
        tries = await client.probe(url, rule["tries"], rule["stop_after_s"], rule["fresh_s"])
    except Unresolved:
        return failed(place, url, "its name does not resolve in DNS", 1, notes)
    good = [one for one in tries if "status" in one]
    if not good:
        return failed(place, url, FAILED[tries[-1]["error"]], len(tries), notes)
    last = good[-1]
    code, latency = last["status"], round(statistics.median(one["ms"] for one in good))
    up, healthy = all(one["status"] < 500 for one in good), len(good) == len(tries) and all(200 <= one["status"] < 400 for one in good)
    shape = last["json"]
    label = f"HTTP {code}" + (f" {WORDS[code]}" if code in WORDS else "")
    body = " with valid JSON" if shape else ""
    wanted, within, over = (form.search(ask.question) for form in (WANTED, WITHIN, OVER))
    took = f" in {latency:,} ms" if within or TIMED.search(ask.question) else ""   # otherwise the time stands in latency_ms only
    if wanted and int(wanted[1]) != code:
        lead = f"No, {place} returned {label}, not {wanted[1]}"
    elif within and latency > milliseconds(within):
        lead = f"No, {place} answered {label} in {latency:,} ms, not under {limit(within)}"
    elif over and healthy:
        more = latency > milliseconds(over)
        lead = f"{'Yes' if more else 'No'}, {place} answered {label} in {latency:,} ms, {'' if more else 'not '}over {limit(over)}"
    elif JSON.search(ask.question) and up and not shape:
        lead = f"No, {place} returned {label}{took}, but the body is not JSON"
    elif not up:
        lead = f"No, {place} is not healthy: it returned {label}{took}"
    elif len(good) < len(tries):
        lost = next(one["error"] for one in tries if "error" in one)
        lead = f"{place} is unstable: {len(good)} of {len(tries)} tries were answered ({label}{took}) and in the others {FAILED[lost]}"
    elif wanted:
        lead = f"Yes, {place} returned {label}{took}{body}"
    elif not healthy:
        lead = f"No, {place} returned {label}{took}; the server itself is up"
    else:
        lead = f"{'Now ' if past else 'Yes, '}{place} is up and returned {label}{took}{body}" + ("; its state in the past is not recorded here" if past else "")
    if last["redirects"]:
        notes.append(f"{last['redirects']} redirect{'s' * (last['redirects'] > 1)} led to {urlsplit(last['url']).hostname}.")
    if not last["whole"]:
        notes.append("The body is larger than 1 MB; reading stopped there and its JSON was not checked.")
    return reply(led(ask.question, lead + "."), verdict="healthy" if healthy else "up" if up else "unhealthy", method=METHOD,
                 confidence="partial" if past or left else "single",
                 fields={"up": up, "healthy": healthy, "status_code": code, "latency_ms": latency, "json_valid": shape is not None if last["whole"] else None},
                 url=url, final_url=last["url"], content_type=last["type"], bytes=last["bytes"], checks=len(tries), answered=len(good), locations=1, json_shape=shape,
                 evidence=[{"source": f"direct request to {host}", "url": url, "retrieved_at": last["read_at"]}],
                 limitations=[*notes, "Measured from one location (a server in one data centre); other regions can see another result."])
