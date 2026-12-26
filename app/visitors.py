"""Who a visitor is: the network address, stored only as a keyed hash (spec 007, FR-006).

A protection against casual misuse, not a guarantee. The daily AI budget is the real cap.
"""

import hashlib
import hmac
from ipaddress import IPv6Address, ip_address, ip_network

from starlette.requests import Request


def visitor_address(request: Request, trusted_proxies: int) -> str:
    """The address that the outermost trusted proxy saw, or the direct caller without a proxy.

    A caller can write anything into X-Forwarded-For, but every proxy adds its entry on the right.
    So the entries are counted from the right, and never read from the left.
    """
    direct = request.client.host if request.client else ""
    if trusted_proxies == 0:
        return direct
    lines = request.headers.getlist("X-Forwarded-For")
    entries = [entry.strip() for line in lines for entry in line.split(",")]
    return entries[-trusted_proxies] if len(entries) >= trusted_proxies else direct


def visitor_id(address: str, secret: str) -> str:
    return hmac.new(secret.encode(), _network(address).encode(), hashlib.sha256).hexdigest()


def _network(address: str) -> str:
    """One IPv6 connection has a whole /64, so all of its addresses are the same visitor."""
    try:
        ip = ip_address(address)
    except ValueError:
        return address
    if not isinstance(ip, IPv6Address):
        return str(ip)
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ip_network((ip, 64), strict=False))
