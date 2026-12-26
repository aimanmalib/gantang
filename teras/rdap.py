"""Registration date of a domain from its registry over RDAP (RFC 9082/9083). The registry's address comes from IANA's bootstrap file and is
opened through the same guard as any address in a question."""
import base64
import datetime as dt
import json

from teras.klien import SourceDown


async def server_for(client, name):
    """(address of the registry's RDAP service, the longest matching suffix) for a name."""
    reading = await client.fetch("rdap-bootstrap")
    labels, held = name.split("."), {}
    for suffixes, addresses in reading.json()["services"]:
        for suffix in suffixes:
            held[suffix.lower()] = addresses
    for cut in range(1, len(labels)):
        suffix = ".".join(labels[cut:])
        if suffix in held:
            secure = [address for address in held[suffix] if address.startswith("https://")]
            return (secure or held[suffix])[0].rstrip("/"), suffix
    raise SourceDown(f"the registry of .{labels[-1]} offers no RDAP")


def date_of(body):
    for event in body.get("events", []):
        if event.get("eventAction") == "registration":
            try:
                return dt.date.fromisoformat(event["eventDate"][:10])
            except (KeyError, ValueError):
                return None
    return None


async def registered(client, host):
    """(domain, registration date, evidence). The registered domain is the shortest name under the suffix that the registry knows: example.com
    for www.example.com, google.co.uk for www.google.co.uk."""
    base, suffix = await server_for(client, host)
    labels, under = host.split("."), len(suffix.split("."))
    for size in range(under + 1, min(len(labels), under + 2) + 1):
        name = ".".join(labels[-size:])
        try:
            held = await client.named(f"{base}/domain/{name}")
        except Exception as error:   # httpx and socket errors, and OSError from a recording
            if isinstance(error, SourceDown) or type(error).__module__.split(".")[0] in ("httpx", "httpcore", "builtins"):
                raise SourceDown("the registry did not answer") from None
            raise
        if held["status"] != 200:
            continue
        try:
            when = date_of(json.loads(base64.b64decode(held["body"])))
        except ValueError:
            when = None
        if when:
            return name, when, {"source": f"RDAP of the .{suffix} registry", "url": held["url"], "retrieved_at": held["read_at"]}
    raise SourceDown("the registry gave no registration date")
