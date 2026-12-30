"""Where a request may go, and the client that holds it there (`model-endpoint`).

A key and a question go to the endpoint's address alone. Plain `http` goes only to this machine or a private network,
by the address that the name resolves to as the request is sent; a redirect is not followed; and nothing of the
environment adds a proxy.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable, Coroutine
from typing import Any

import httpx2

from minetl.unify.settings import Endpoint

# loopback aside: RFC 1918 and RFC 4193
_PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))
# what a client puts a credential in
_CREDENTIALS = ("authorization", "x-api-key")

Hook = Callable[[httpx2.Request], Coroutine[Any, Any, None]]


class AddressError(RuntimeError):
    """A request that may not be sent."""


def is_near(address: str) -> bool:
    """Whether an IP address is this machine's or a private network's."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or any(ip in network for network in _PRIVATE)


def _resolved(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise AddressError(f"{host} resolves to no address: nothing was sent") from None
    return [str(sockaddr[0]) for *_, sockaddr in found]


async def _listening(addresses: list[str], port: int) -> str:
    """The first that takes a connection: `localhost` names two, and a server often listens on one."""
    for address in addresses[:-1]:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(address, port), timeout=5)
        except OSError:  # a time-out is one
            continue
        writer.close()
        return address
    return addresses[-1]


def holding(endpoint: Endpoint) -> Hook:
    """What every request of an endpoint passes before it is sent."""
    assert endpoint.address is not None
    home = httpx2.URL(endpoint.address)

    async def hold(request: httpx2.Request) -> None:
        url = request.url
        if (url.scheme, url.host, url.port) != (home.scheme, home.host, home.port):
            raise AddressError(f"a request for another address than {home.host}: nothing was sent")
        if endpoint.key_env is None:
            for header in _CREDENTIALS:
                request.headers.pop(header, None)
        if url.scheme == "http":
            found = await asyncio.to_thread(_resolved, url.host, url.port or 80)
            if not found or not all(is_near(a) for a in found):
                raise AddressError(f"plain http to {url.host}, which is not private: nothing was sent")
            # to an address that was looked at, so that a second look-up cannot send it elsewhere
            request.url = url.copy_with(host=await _listening(found, url.port or 80))

    return hold


def http_client(endpoint: Endpoint, *hooks: Hook) -> httpx2.AsyncClient:
    """The client of an endpoint: its own rule first, then what a caller adds."""
    return httpx2.AsyncClient(
        follow_redirects=False, trust_env=False, event_hooks={"request": [holding(endpoint), *hooks]}
    )
