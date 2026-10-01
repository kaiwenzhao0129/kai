"""Outbound connections try IPv4 before IPv6.

On 2026-10-01 Venus's Wi-Fi handed out IPv6 addresses it did not route: every
IPv6 connection - to Google, to Cloudflare, to the owner's own site - went
nowhere. curl falls back to IPv4 at once; Python's `socket.create_connection`
tries the addresses in the order `getaddrinfo` gives them, IPv6 first, and
waits out the whole timeout on each. The calendar tool sat on it until the
30-second tool limit abandoned it, and she answered nothing.

Reordering, not filtering: IPv6 is still tried, after IPv4, so a host that
only has IPv6 is still reached.
"""

from __future__ import annotations

import socket
from typing import Any

_original = socket.getaddrinfo
_installed = False


def ipv4_first(infos: list[Any]) -> list[Any]:
    """The same addresses, IPv4 ones first, otherwise in their given order."""
    return sorted(infos, key=lambda info: info[0] != socket.AF_INET)


def prefer_ipv4() -> None:
    """Make every lookup in this process list IPv4 addresses first. Idempotent."""
    global _installed
    if _installed:
        return

    def getaddrinfo(*args: Any, **kwargs: Any) -> list[Any]:
        return ipv4_first(_original(*args, **kwargs))

    socket.getaddrinfo = getaddrinfo
    _installed = True
