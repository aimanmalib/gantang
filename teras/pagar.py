"""Guard for connections to a host the caller names: public addresses only, few ports, few redirects, small bodies.

The name is resolved here, every address is checked, and the connection goes to the checked address itself. A name that changes its
answer between the check and the connection therefore gains nothing.
"""
import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

from teras.tetapan import limits

NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Blocked(Exception):
    """The target is not something this service connects to. The message is safe to show."""


def is_public(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if ip.teredo or (inner is not None and not is_public(str(inner))):
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local)


class Unresolved(Blocked):
    """The name has no address, so there is nothing to connect to."""


async def system_resolver(host, port):
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(entry[4][0] for entry in found))


async def public_addresses(host, port, resolver=system_resolver):
    """Every address of the host, or Blocked when any one of them is not public."""
    if port not in limits()["guard"]["ports"]:
        raise Blocked(f"port {port} is not allowed")
    try:
        found = [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        try:
            found = await resolver(host, port)
        except OSError:
            raise Unresolved(f"{host} does not resolve") from None
    if not found:
        raise Unresolved(f"{host} does not resolve")
    if not all(is_public(address) for address in found):
        raise Blocked(f"{host} points to an address that is not public")
    return found


async def guarded_get(url, resolver=system_resolver, transport=None, cut=False):
    """GET a caller-supplied URL. Returns (final url, status, headers, body, hops). `cut` stops reading at the size limit instead of refusing."""
    guard, hops = limits()["guard"], []
    headers = {"User-Agent": limits()["user_agent"], "Accept-Encoding": "identity"}
    async with httpx.AsyncClient(transport=transport, trust_env=False, timeout=limits()["upstream_timeout_s"]) as client:
        while True:
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
                raise Blocked("only plain http and https addresses are allowed")
            try:
                port = parts.port or (443 if parts.scheme == "https" else 80)
            except ValueError:
                raise Blocked("the port is not valid") from None
            address = (await public_addresses(parts.hostname, port, resolver))[0]
            hops.append(url)
            literal = f"[{address}]" if ":" in address else address
            target = httpx.URL(url).copy_with(host=literal)
            async with client.stream("GET", target, headers={**headers, "Host": parts.netloc},
                                     extensions={"sni_hostname": parts.hostname}, follow_redirects=False) as reply:
                location = reply.headers.get("location")
                if reply.is_redirect and location:
                    if len(hops) > guard["max_redirects"]:
                        raise Blocked(f"more than {guard['max_redirects']} redirects")
                    url = urljoin(url, location)
                    continue
                body = bytearray()
                async for chunk in reply.aiter_raw():
                    body += chunk
                    if len(body) > guard["max_body_bytes"] and cut:
                        break
                    if len(body) > guard["max_body_bytes"]:
                        raise Blocked(f"the body is larger than {guard['max_body_bytes']} bytes")
                return url, reply.status_code, dict(reply.headers), bytes(body), hops
