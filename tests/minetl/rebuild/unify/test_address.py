"""The rule on addresses: what may be sent, and where."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import httpx2
import pytest

from minetl.unify.names import ProviderName
from minetl.unify.providers.address import AddressError, holding, http_client, is_near
from minetl.unify.settings import Endpoint


def _endpoint(address: str, key_env: str | None = None) -> Endpoint:
    return Endpoint(provider=ProviderName.OPENAI, address=address, key_env=key_env, timeout_s=5)


def _held(endpoint: Endpoint, url: str | None = None) -> httpx2.Request:
    sent = httpx2.Request("POST", url or f"{endpoint.address}/chat/completions", headers={"Authorization": "Bearer k"})
    asyncio.run(holding(endpoint)(sent))
    return sent


def _resolving(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    def found(host: str, port: int, *args: Any, **said: Any) -> list[tuple[Any, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", found)


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "127.9.9.9", "::1", "10.0.0.5", "172.31.0.1", "192.168.1.9", "fd12::1", "::ffff:10.0.0.1"]
)
def test_this_machine_and_a_private_network_are_near(address: str) -> None:
    assert is_near(address)


@pytest.mark.parametrize("address", ["8.8.8.8", "172.32.0.1", "169.254.1.1", "0.0.0.0", "2001:4860::1", "100.64.0.1"])
def test_anything_else_is_not(address: str) -> None:
    assert not is_near(address)


def test_plain_http_to_a_private_address_is_sent_to_the_address_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolving(monkeypatch, "192.168.1.9")
    sent = _held(_endpoint("http://nearby.example:8080/v1"))
    assert sent.url.host == "192.168.1.9"
    assert sent.headers["host"] == "nearby.example:8080"


@pytest.mark.parametrize(
    ("address", "resolves"),
    [("http://8.8.8.8/v1", ["8.8.8.8"]), ("http://nearby.example/v1", ["10.0.0.1", "8.8.8.8"])],
    ids=["a public address", "a name that resolves to one"],
)
def test_plain_http_to_a_public_address_is_refused_before_anything_is_sent(
    monkeypatch: pytest.MonkeyPatch, address: str, resolves: list[str]
) -> None:
    _resolving(monkeypatch, *resolves)
    with pytest.raises(AddressError, match="nothing was sent"):
        _held(_endpoint(address))


def test_https_goes_to_any_address() -> None:
    assert _held(_endpoint("https://api.example/v1")).url.host == "api.example"


@pytest.mark.parametrize("url", ["https://other.example/v1", "http://api.example/v1", "https://api.example:8443/v1"])
def test_nothing_goes_to_another_address_than_the_endpoints(url: str) -> None:
    with pytest.raises(AddressError):
        _held(_endpoint("https://api.example/v1", "A_KEY"), url)


def test_with_no_key_named_no_credential_is_sent() -> None:
    assert "authorization" not in _held(_endpoint("https://api.example/v1")).headers
    assert _held(_endpoint("https://api.example/v1", "A_KEY")).headers["authorization"] == "Bearer k"


def test_the_client_follows_no_redirect_and_takes_no_proxy_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://8.8.8.8:1")
    client = http_client(_endpoint("https://api.example/v1"))
    assert (client.follow_redirects, client.trust_env) == (False, False)
