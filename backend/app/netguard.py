"""netguard.py - a page address that a PERSON typed is opened only on the open internet.

1 Jan 2027: sign-up is open to everybody, and the Tailor page's "paste the link" let this server open any address, also its own
neighbours (log store, databases, the cloud's metadata page) and hand back the text. This container stands in the same network.

The check sits at the CONNECTION, not at the text of the address: each name is looked up once, every answer has to be a public
address, and the connection goes to exactly that address. So a redirect, a name that changes its answer between check and use,
and every ATS reader that builds its own address pass the same door.
"""
from __future__ import annotations

import ipaddress
import socket

import anyio
import httpcore
import httpx

PORTS = (80, 443)



def public_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    a = getattr(a, "ipv4_mapped", None) or getattr(a, "sixtofour", None) or a
    return bool(a.is_global and not a.is_multicast)


async def _look_up(host: str, port: int) -> list:
    rows = await anyio.to_thread.run_sync(lambda: socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP))
    return [r[4][0] for r in rows]


class _Door(httpcore.AsyncNetworkBackend):
    def __init__(self, inner):
        self._inner = inner

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if port not in PORTS:
            raise httpcore.ConnectError("not a public page (port %s)" % port)
        try:
            found = await _look_up(host, port)
        except (OSError, UnicodeError) as e:
            raise httpcore.ConnectError("this name can not be found (%s)" % type(e).__name__)
        if not found or not all(public_ip(a) for a in found):
            raise httpcore.ConnectError("not a public page")
        last = None
        for a in found[:3]:                     # a host with a dead IPv6 address still works
            try:
                return await self._inner.connect_tcp(a, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                last = e
        raise last

    async def connect_unix_socket(self, *a, **k):
        raise httpcore.ConnectError("not a public page")

    async def sleep(self, seconds):
        await self._inner.sleep(seconds)


def transport() -> httpx.AsyncHTTPTransport:
    """For httpx.AsyncClient(transport=...). With an own transport httpx ignores proxies of the environment."""
    t = httpx.AsyncHTTPTransport()
    t._pool._network_backend = _Door(t._pool._network_backend)     # tests/test_strangers.py fails when a new httpx moves this
    return t
