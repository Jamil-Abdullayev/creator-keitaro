"""Thin async client for the Keitaro Admin API (v1)."""

from __future__ import annotations

import logging
from typing import Any, TypeVar

import httpx
from pydantic import TypeAdapter, ValidationError

from app.errors import KeitaroError, KeitaroNotFoundError, KeitaroRejectedError
from app.keitaro.schemas import (
    KeitaroCampaign,
    KeitaroOffer,
    KeitaroRef,
    KeitaroStream,
    KeitaroStreamOffer,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

_REJECTED_STATUSES = {400, 406, 422}


class KeitaroClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Api-Key": api_key, "Accept": "application/json"},
            timeout=timeout,
            # Retries cover connection failures only, so a request is never sent twice.
            transport=transport or httpx.AsyncHTTPTransport(retries=2),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # --- campaigns -------------------------------------------------------

    async def list_campaigns(self) -> list[KeitaroCampaign]:
        return await self._request(list[KeitaroCampaign], "GET", "/campaigns")

    async def get_campaign(self, campaign_id: int) -> KeitaroCampaign:
        return await self._request(KeitaroCampaign, "GET", f"/campaigns/{campaign_id}")

    async def create_campaign(self, payload: dict[str, Any]) -> KeitaroCampaign:
        return await self._request(KeitaroCampaign, "POST", "/campaigns", json=payload)

    async def delete_campaign(self, campaign_id: int) -> None:
        await self._request(Any, "DELETE", f"/campaigns/{campaign_id}")

    # --- streams ---------------------------------------------------------

    async def list_streams(self, campaign_id: int) -> list[KeitaroStream]:
        return await self._request(list[KeitaroStream], "GET", f"/campaigns/{campaign_id}/streams")

    async def get_stream(self, stream_id: int) -> KeitaroStream:
        return await self._request(KeitaroStream, "GET", f"/streams/{stream_id}")

    async def create_stream(self, payload: dict[str, Any]) -> KeitaroStream:
        return await self._request(KeitaroStream, "POST", "/streams", json=payload)

    async def replace_stream_offers(
        self, stream_id: int, offers: list[KeitaroStreamOffer]
    ) -> KeitaroStream:
        """PUT with ``offers`` replaces the whole offer set of the stream."""
        payload = {"offers": [offer.model_dump() for offer in offers]}
        return await self._request(KeitaroStream, "PUT", f"/streams/{stream_id}", json=payload)

    # --- read-only catalog -----------------------------------------------

    async def list_offers(self) -> list[KeitaroOffer]:
        return await self._request(list[KeitaroOffer], "GET", "/offers")

    async def list_campaign_groups(self) -> list[KeitaroRef]:
        return await self._request(list[KeitaroRef], "GET", "/groups", params={"type": "campaigns"})

    async def list_domains(self) -> list[KeitaroRef]:
        return await self._request(list[KeitaroRef], "GET", "/domains")

    async def list_traffic_sources(self) -> list[KeitaroRef]:
        return await self._request(list[KeitaroRef], "GET", "/traffic_sources")

    # --- transport -------------------------------------------------------

    async def _request(
        self,
        response_type: type[T] | Any,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> T:
        try:
            response = await self._http.request(method, path, json=json, params=params)
        except httpx.HTTPError as exc:
            logger.warning("Keitaro %s %s failed: %r", method, path, exc)
            raise KeitaroError(f"Keitaro is unreachable ({type(exc).__name__})") from exc

        if not response.is_success:
            raise self._to_error(method, path, response)

        try:
            return TypeAdapter(response_type).validate_python(response.json())
        except (ValueError, ValidationError) as exc:
            logger.error("Keitaro %s %s returned an unexpected body: %s", method, path, exc)
            raise KeitaroError(f"Unexpected response from Keitaro for {method} {path}") from exc

    @staticmethod
    def _to_error(method: str, path: str, response: httpx.Response) -> Exception:
        message = _error_message(response)
        status = response.status_code
        logger.warning("Keitaro %s %s -> %s: %s", method, path, status, message)

        if status in (401, 403):
            return KeitaroError("Keitaro rejected the API key (check KEITARO_API_KEY)")
        if status == 404:
            return KeitaroNotFoundError(f"Keitaro: {message}")
        if status in _REJECTED_STATUSES:
            return KeitaroRejectedError(f"Keitaro: {message}")
        return KeitaroError(f"Keitaro responded with {status}: {message}")


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200] or response.reason_phrase
    if isinstance(body, dict):
        for key in ("error", "detail", "message"):
            if body.get(key):
                return str(body[key])
    return str(body)[:200]
