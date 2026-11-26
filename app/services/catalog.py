"""Read-through cache of the Keitaro offers catalog.

Keitaro has no server-side offer search, so the autocomplete filters the full list;
a short TTL keeps it to one upstream request per burst of typing.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable

from app.errors import InvalidInputError
from app.keitaro.client import KeitaroClient
from app.keitaro.schemas import KeitaroOffer


class OfferCatalog:
    def __init__(self, keitaro: KeitaroClient, ttl: float = 60.0) -> None:
        self._keitaro = keitaro
        self._ttl = ttl
        self._offers: dict[int, KeitaroOffer] = {}
        self._loaded_at: float | None = None
        self._lock = asyncio.Lock()

    async def _load(self, *, force: bool = False) -> dict[int, KeitaroOffer]:
        async with self._lock:
            expired = self._loaded_at is None or time.monotonic() - self._loaded_at > self._ttl
            if force or expired:
                offers = await self._keitaro.list_offers()
                self._offers = {offer.id: offer for offer in offers}
                self._loaded_at = time.monotonic()
            return self._offers

    async def search(self, query: str, limit: int = 20) -> list[KeitaroOffer]:
        """Active offers whose name contains the query or whose id starts with it."""
        offers = await self._load()
        needle = query.strip().casefold()
        matches = (
            offer
            for offer in offers.values()
            if offer.state == "active"
            and (not needle or needle in offer.name.casefold() or str(offer.id).startswith(needle))
        )
        return sorted(matches, key=lambda offer: offer.id)[:limit]

    async def get(self, offer_id: int) -> KeitaroOffer:
        offers = await self._load()
        if offer_id not in offers:
            # The offer may have been created after the cache was filled.
            offers = await self._load(force=True)
        if offer_id not in offers:
            raise InvalidInputError(f"Offer {offer_id} does not exist in Keitaro")
        return offers[offer_id]

    async def names(self, offer_ids: Iterable[int]) -> dict[int, str]:
        wanted = set(offer_ids)
        if not wanted:
            return {}
        offers = await self._load()
        if not wanted <= offers.keys():
            offers = await self._load(force=True)
        return {offer_id: offers[offer_id].name for offer_id in wanted if offer_id in offers}
