"""Who answers questions. A provider is one small file behind one port (`port.Provider`), and a line here."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from minetl.unify.calls import Call
from minetl.unify.names import ProviderName
from minetl.unify.providers.port import Provider
from minetl.unify.settings import Settings
from minetl.usage.pricebook import PriceBook


def providers_of(settings: Settings, catalog: Path, pack: Path, calls: Iterable[Call] = ()) -> dict[str, Provider]:
    """A provider for each endpoint that a route or a waiting call of `calls` names, by its name. No other is built,
    so no SDK is loaded that nothing needs."""
    out: dict[str, Provider] = {}
    needed = settings.needed(calls)
    for name, endpoint in settings.endpoints.items():
        if name not in needed:
            continue
        match endpoint.provider:
            case ProviderName.SESSION:
                from minetl.unify.providers.session import Session

                out[name] = Session(pack)
            case ProviderName.ANTHROPIC | ProviderName.OPENAI:
                from minetl.unify.providers.api import Api

                out[name] = Api(settings, PriceBook.load(catalog / "minetl" / "prices.yaml"), name)
    return out
