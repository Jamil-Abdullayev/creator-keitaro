"""In-memory stand-in for the Keitaro Admin API, plugged in as an httpx transport.

It mirrors the behaviour of the endpoints the wrapper uses: PUT /streams/{id}
replaces the offer set, unknown references are rejected with 406, and so on.
"""

from __future__ import annotations

import itertools
import json
from typing import Any

import httpx

OFFERS = [
    {"id": 18001, "name": "18001 Detoxin [HAIR-CL]", "state": "active", "country": ["CL"]},
    {"id": 18002, "name": "18002 Fungiclean [PARASITE-TH]", "state": "active", "country": ["TH"]},
    {"id": 18003, "name": "18003 Miaflow [BEAUTY-RO]", "state": "active", "country": ["RO"]},
    {"id": 18004, "name": "18004 Oxys [BEAUTY-CL]", "state": "active", "country": ["CL"]},
]
GROUP = {"id": 10332, "name": "FORTESTS", "type": "campaigns"}
DOMAIN = {"id": 1813, "name": "kt-emulator.test", "state": "active"}
SOURCE = {"id": 836, "name": "FORTESTS", "state": "active"}


class FakeKeitaro(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.campaigns: dict[int, dict[str, Any]] = {}
        self.streams: dict[int, dict[str, Any]] = {}
        self.requests: list[tuple[str, str, Any]] = []
        self.fail_stream_creation_at: int | None = None  # 1-based index of the POST to fail
        self._ids = itertools.count(100)
        self._stream_posts = 0

    # --- test helpers ----------------------------------------------------

    def calls(self, method: str, path_prefix: str = "") -> list[tuple[str, str, Any]]:
        return [r for r in self.requests if r[0] == method and r[1].startswith(path_prefix)]

    def campaign_streams(self, campaign_id: int) -> list[dict[str, Any]]:
        streams = [s for s in self.streams.values() if s["campaign_id"] == campaign_id]
        return sorted(streams, key=lambda s: s["position"])

    def shares(self, stream_id: int) -> dict[int, int]:
        return {o["offer_id"]: o["share"] for o in self.streams[stream_id]["offers"]}

    def set_offers(self, stream_id: int, shares: dict[int, int]) -> None:
        """Simulate somebody editing the stream directly in Keitaro."""
        self.streams[stream_id]["offers"] = self._build_offers(stream_id, shares)

    # --- transport -------------------------------------------------------

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/admin_api/v1")
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, path, body))

        if request.headers.get("Api-Key") != "test-key":
            return self._json(401, {"error": "Unauthorized"})

        parts = path.strip("/").split("/")
        handler = getattr(self, f"_{request.method.lower()}_{parts[0]}", None)
        if handler is None:
            return self._json(404, {"detail": "Not Found"})
        return handler(parts[1:], body)

    @staticmethod
    def _json(status: int, payload: Any) -> httpx.Response:
        return httpx.Response(status, json=payload)

    def _build_offers(self, stream_id: int, shares: dict[int, int]) -> list[dict[str, Any]]:
        return [
            {
                "id": next(self._ids),
                "stream_id": stream_id,
                "offer_id": offer_id,
                "share": share,
                "state": "active",
            }
            for offer_id, share in shares.items()
        ]

    # --- catalog ---------------------------------------------------------

    def _get_offers(self, rest: list[str], _body: Any) -> httpx.Response:
        return self._json(200, OFFERS)

    def _get_groups(self, rest: list[str], _body: Any) -> httpx.Response:
        return self._json(200, [GROUP])

    def _get_domains(self, rest: list[str], _body: Any) -> httpx.Response:
        return self._json(200, [DOMAIN])

    def _get_traffic_sources(self, rest: list[str], _body: Any) -> httpx.Response:
        return self._json(200, [SOURCE])

    # --- campaigns -------------------------------------------------------

    def _get_campaigns(self, rest: list[str], _body: Any) -> httpx.Response:
        if not rest:
            return self._json(200, sorted(self.campaigns.values(), key=lambda c: -c["id"]))
        campaign = self.campaigns.get(int(rest[0]))
        if campaign is None:
            return self._json(404, {"error": "Campaign not found"})
        if len(rest) == 2 and rest[1] == "streams":
            return self._json(200, self.campaign_streams(campaign["id"]))
        return self._json(200, campaign)

    def _post_campaigns(self, rest: list[str], body: Any) -> httpx.Response:
        if not body.get("name"):
            return self._json(406, {"error": "name is required"})
        if body.get("group_id") not in (None, GROUP["id"]):
            return self._json(406, {"error": f"group_id: {body['group_id']} does not exist"})
        campaign = {"id": next(self._ids), "state": "active", "alias": "generated", **body}
        self.campaigns[campaign["id"]] = campaign
        return self._json(200, campaign)

    def _delete_campaigns(self, rest: list[str], _body: Any) -> httpx.Response:
        campaign = self.campaigns.pop(int(rest[0]), None)
        if campaign is None:
            return self._json(404, {"error": "Campaign not found"})
        self.streams = {k: s for k, s in self.streams.items() if s["campaign_id"] != campaign["id"]}
        return self._json(200, {**campaign, "state": "deleted"})

    # --- streams ---------------------------------------------------------

    def _get_streams(self, rest: list[str], _body: Any) -> httpx.Response:
        stream = self.streams.get(int(rest[0]))
        if stream is None:
            return self._json(404, {"error": "Stream not found"})
        return self._json(200, stream)

    def _post_streams(self, rest: list[str], body: Any) -> httpx.Response:
        self._stream_posts += 1
        if self._stream_posts == self.fail_stream_creation_at:
            return self._json(500, {"error": "boom"})
        if body["campaign_id"] not in self.campaigns:
            return self._json(406, {"error": "campaign_id does not exist"})
        error = self._validate_offers(body.get("offers", []))
        if error:
            return self._json(406, {"error": error})

        stream_id = next(self._ids)
        stream = {
            "id": stream_id,
            "state": "active",
            "position": 0,
            "filters": [],
            **body,
            "offers": self._build_offers(
                stream_id, {o["offer_id"]: o["share"] for o in body.get("offers", [])}
            ),
        }
        self.streams[stream_id] = stream
        return self._json(200, stream)

    def _put_streams(self, rest: list[str], body: Any) -> httpx.Response:
        stream = self.streams.get(int(rest[0]))
        if stream is None:
            return self._json(404, {"error": "Stream not found"})
        if "offers" in body:
            error = self._validate_offers(body["offers"])
            if error:
                return self._json(406, {"error": error})
            stream["offers"] = self._build_offers(
                stream["id"], {o["offer_id"]: o["share"] for o in body["offers"]}
            )
        return self._json(200, stream)

    @staticmethod
    def _validate_offers(offers: list[dict[str, Any]]) -> str | None:
        known = {offer["id"] for offer in OFFERS}
        seen: set[int] = set()
        for offer in offers:
            if offer["offer_id"] not in known:
                return f"offers: offer {offer['offer_id']} does not exist"
            if offer["offer_id"] in seen:
                return f"offers: offer {offer['offer_id']} is listed twice"
            seen.add(offer["offer_id"])
        return None
