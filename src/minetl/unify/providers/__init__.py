"""Who answers questions. A provider is one small file behind one port (`port.Provider`), and a line here."""

from __future__ import annotations

from pathlib import Path

from minetl.unify.names import ProviderName
from minetl.unify.providers.port import Provider
from minetl.unify.settings import Settings
from minetl.usage.pricebook import PriceBook


def provider_of(settings: Settings, catalog: Path, pack: Path) -> Provider:
    """The provider of the first route. An SDK is loaded only when its provider is the one."""
    endpoint = next(route.endpoint for _, _, route in settings.routes())
    match settings.endpoints[endpoint].provider:
        case ProviderName.SESSION:
            from minetl.unify.providers.session import Session

            return Session(pack)
        case ProviderName.ANTHROPIC:
            from minetl.unify.providers.anthropic import Anthropic

            return Anthropic(settings, PriceBook.load(catalog / "minetl" / "prices.yaml"), endpoint=endpoint)
        case ProviderName.OPENAI:
            raise ValueError(f"endpoint `{endpoint}`: no provider speaks the compatible protocol yet")
