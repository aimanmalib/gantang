"""Values from publishers that no service reads, for the intents the network scores on a field.

One function per intent: it returns {key of the question: expected value}. An intent that is scored on a field and has no function here
cannot pass the gate.
"""
import csv
import datetime as dt
import hashlib
import io
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import dns.message
import dns.query
import dns.rcode
import httpx

from teras import cvss
from teras.tetapan import intent_specs, limits
from ukur import sijil_openssl


def norges_bank(url):
    """Units of each currency for one US dollar, crossed through the Norwegian krone."""
    reply = httpx.get(url, headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    reply.raise_for_status()
    return crossed(reply.text)


def crossed(text):
    kroner = {row["BASE_CUR"]: float(row["OBS_VALUE"]) / 10 ** int(row["UNIT_MULT"]) for row in csv.DictReader(io.StringIO(text), delimiter=";")}
    return {code: kroner["USD"] / value for code, value in kroner.items()}


def rates(urls):
    return norges_bank(urls["norges-bank"])


def hundred_dollars(urls):
    return {code: 100 * rate for code, rate in rates(urls).items()}


def heathrow(text):
    """Air temperature of the newest hour in the German Weather Service's file of station 03772 (London Heathrow)."""
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    column = rows[0].index("dry_bulb_temperature_at_2_meter_above_ground")
    return next(float(row[column].replace(",", ".")) for row in rows[3:] if row[column] != "---")


def thermometers(urls):
    """Air temperature in the three cities the network asks about. London and Tokyo: other weather services' readings of other stations. Karachi has no open
    official feed, so Open-Meteo's analysis is used: the service reads its forecast, but takes the current temperature from station reports alone."""
    with httpx.Client(headers={"User-Agent": limits()["user_agent"]}, timeout=20) as client:
        def read(url):
            return client.get(url).raise_for_status()
        moment = dt.datetime.fromisoformat(read(urls["jma-time"]).text.strip())
        return {"London": heathrow(read(urls["dwd-heathrow"]).content.decode("latin-1")),
                "Tokyo": read(urls["jma-map"].replace("{time}", f"{moment:%Y%m%d%H%M%S}")).json()[urls["jma-tokyo"]]["temp"][0],
                "Karachi": read(urls["karachi"]).json()["current"]["temperature_2m"]}


def certificates(_):
    """{host: whether openssl accepts its certificate} for the hosts the network asks about."""
    hosts = intent_specs()["SSL_VERIFICATION_CERT"]["penilai"]["question_keys"]
    with ThreadPoolExecutor(len(hosts)) as pool:
        return dict(zip(hosts, pool.map(sijil_openssl.valid, hosts), strict=True))


def vector_scores(urls):
    """{CVE: CVSS v3 base score} for the CVEs the network asks about, computed here from a v3 vector read from OSV, or from CIRCL's Vulnerability-Lookup
    for a CVE that OSV does not hold (one outside open source packages). cve-score reads neither."""
    keys = intent_specs()["CVE_LOOKUP_CVSS"]["penilai"]["question_keys"]
    with httpx.Client(headers={"User-Agent": limits()["user_agent"]}, timeout=20) as client:
        def score(key):
            reply = client.get(urls["osv-vulns"].replace("{key}", key))
            if reply.status_code == 200:
                vectors = [row["score"] for row in reply.json().get("severity", []) if row["type"] == "CVSS_V3"]
            else:
                vectors = re.findall(r"CVSS:3\.[01]/[A-Z:/]+", client.get(urls["circl-vulns"].replace("{key}", key)).raise_for_status().text)
            return max(cvss.base_score(vector) for vector in vectors)
        return {key: score(key) for key in keys}


def blocked(host, resolver):
    """Whether a filtering resolver that no service asks refuses the name. The names the network asks about exist, so "no such name" means blocked."""
    reply = dns.query.udp(dns.message.make_query(host, "A"), resolver, timeout=5)
    if reply.rcode() not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
        raise ValueError(f"{resolver} answered {dns.rcode.to_text(reply.rcode())} for {host}")
    return reply.rcode() == dns.rcode.NXDOMAIN


def safe_links(urls):
    """{link: whether CleanBrowsing's security filter lets its host through}."""
    return {key: not blocked(urlsplit(key).hostname, urls["cleanbrowsing"]) for key in intent_specs()["URL_SCAN_VERDICT"]["penilai"]["question_keys"]}


def reported(urls):
    """{address or name: whether it is reported}: an address at StopForumSpam, a name at CleanBrowsing's security filter."""
    keys = intent_specs()["THREAT_INTELLIGENCE_INDICATOR"]["penilai"]["question_keys"]
    numbers = [key for key in keys if re.fullmatch(r"[\d.]+", key)]
    reply = httpx.get(urls["stopforumspam"], params=[("json", ""), *(("ip", key) for key in numbers)], headers={"User-Agent": limits()["user_agent"]}, timeout=20)
    listed = {row["value"]: bool(row["appears"]) for row in reply.raise_for_status().json()["ip"]}
    return {key: listed[key] if key in numbers else blocked(key, urls["cleanbrowsing"]) for key in keys}


def known_files(_):
    """{SHA-256: whether it is flagged}, for the files the network asks about, hashed here from their contents: the EICAR test text, which antivirus products are
    meant to flag (eicar.org), and the empty file, in which there is nothing to flag. Any other key has no reference and stops the gate."""
    eicar = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-" + "ANTIVIRUS-TEST-FILE!" + "$H+H*"   # in parts, so that no scanner takes this file for the test file
    files = {hashlib.sha256(text.encode()).hexdigest(): flagged for text, flagged in ((eicar, True), ("", False))}
    return {key: files[key] for key in intent_specs()["MALWARE_DETECTION_HASH"]["penilai"]["question_keys"]}


REFERENCES = {"SSL_VERIFICATION_CERT": certificates, "FX_NOW_EUR": rates, "FX_NOW_CAD": rates, "FX_NOW_SEK": rates, "CURRENCY_EXCHANGE_CONVERT": hundred_dollars,
              "WEATHER_CHECK_TEMPERATURE": thermometers, "CVE_LOOKUP_CVSS": vector_scores,
              "URL_SCAN_VERDICT": safe_links, "THREAT_INTELLIGENCE_INDICATOR": reported,
              "MALWARE_DETECTION_HASH": known_files}
