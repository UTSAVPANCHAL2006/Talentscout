"""Prefer IPv4 when resolving host names.

Some networks advertise IPv6 but cannot route it. Python then tries the IPv6 address first
and waits ~30 s for it to time out before falling back to IPv4, on EVERY new connection.
That turns a 1-second LLM call into a 33-second one. Sorting IPv4 addresses first removes
the stall and changes nothing on networks where both work. Set PREFER_IPV4=0 to disable.
"""

from __future__ import annotations

import os
import socket

_original_getaddrinfo = socket.getaddrinfo


def _ipv4_first(*args, **kwargs):
    infos = _original_getaddrinfo(*args, **kwargs)
    return sorted(infos, key=lambda info: info[0] != socket.AF_INET)


def apply() -> None:
    if os.getenv("PREFER_IPV4", "1") != "0" and socket.getaddrinfo is _original_getaddrinfo:
        socket.getaddrinfo = _ipv4_first
