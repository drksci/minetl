"""Who answers questions. A provider is one small file behind one port (`port.Provider`), and a line here."""

from __future__ import annotations

from pathlib import Path

from minetl.unify.names import ProviderName
from minetl.unify.providers.port import Provider
from minetl.unify.settings import Settings
from minetl.usage.pricebook import PriceBook


def providers_of(settings: Settings, catalog: Path, pack: Path) -> dict[str, Provider]:
    """A provider for each endpoint of the settings, by its name. An SDK is loaded only when an endpoint needs it."""
    out: dict[str, Provider] = {}
    for name, endpoint in settings.endpoints.items():
        match endpoint.provider:
            case ProviderName.SESSION:
                from minetl.unify.providers.session import Session

                out[name] = Session(pack)
            case ProviderName.ANTHROPIC | ProviderName.OPENAI:
                from minetl.unify.providers.api import Api

                out[name] = Api(settings, PriceBook.load(catalog / "minetl" / "prices.yaml"), name)
    return out
