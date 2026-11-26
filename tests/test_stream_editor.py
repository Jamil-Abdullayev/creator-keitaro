"""The editor scenarios from the reference video, end to end through the HTTP API."""

from typing import Any

import httpx
import pytest

from tests.fake_keitaro import FakeKeitaro

A, B, C, D = 18001, 18002, 18003, 18004


class Editor:
    """A campaign whose offer stream starts with offers A, B, C (34/33/33) in Keitaro."""

    def __init__(self, client: httpx.AsyncClient, keitaro: FakeKeitaro) -> None:
        self.client = client
        self.keitaro = keitaro
        self.campaign_id = 0
        self.stream_id = 0

    async def setup(self) -> None:
        created = await self.client.post(
            "/api/campaigns", json={"name": "test_campaign", "geo": "AU", "offer_id": A}
        )
        self.campaign_id = created.json()["id"]
        self.stream_id = created.json()["streams"][1]["id"]
        self.keitaro.set_offers(self.stream_id, {A: 34, B: 33, C: 33})
        await self.fetch()

    async def call(self, method: str, path: str = "", **kwargs: Any) -> httpx.Response:
        return await self.client.request(method, f"/api/streams/{self.stream_id}{path}", **kwargs)

    async def ok(self, method: str, path: str = "", **kwargs: Any) -> dict[str, Any]:
        response = await self.call(method, path, **kwargs)
        assert response.status_code == 200, response.text
        return response.json()

    async def fetch(self) -> dict[str, Any]:
        response = await self.client.post(f"/api/campaigns/{self.campaign_id}/sync")
        assert response.status_code == 200, response.text
        return response.json()["streams"][1]

    async def add(self, offer_id: int) -> dict[str, Any]:
        return await self.ok("POST", "/offers", json={"offer_id": offer_id})

    async def remove(self, offer_id: int) -> dict[str, Any]:
        return await self.ok("DELETE", f"/offers/{offer_id}")

    async def restore(self, offer_id: int) -> dict[str, Any]:
        return await self.ok("POST", f"/offers/{offer_id}/restore")

    async def publish(self) -> dict[str, Any]:
        return await self.ok("POST", "/publish")

    def in_keitaro(self) -> dict[int, int]:
        return self.keitaro.shares(self.stream_id)


def shares(stream: dict[str, Any]) -> dict[int, int]:
    return {o["offer_id"]: o["share"] for o in stream["offers"] if o["status"] == "active"}


def removed(stream: dict[str, Any]) -> list[int]:
    return [o["offer_id"] for o in stream["offers"] if o["status"] == "removed"]


@pytest.fixture
async def editor(client: httpx.AsyncClient, keitaro: FakeKeitaro) -> Editor:
    editor = Editor(client, keitaro)
    await editor.setup()
    return editor


async def test_fetch_shows_keitaro_state(editor: Editor) -> None:
    stream = await editor.fetch()

    assert shares(stream) == {A: 34, B: 33, C: 33}
    assert stream["dirty"] is False


async def test_added_offer_is_a_draft_until_pushed(editor: Editor) -> None:
    stream = await editor.add(D)

    assert shares(stream) == {A: 25, B: 25, C: 25, D: 25}
    assert stream["dirty"] is True
    assert editor.in_keitaro() == {A: 34, B: 33, C: 33}, "Keitaro must not change before push"

    stream = await editor.publish()

    assert stream["dirty"] is False
    assert editor.in_keitaro() == {A: 25, B: 25, C: 25, D: 25}


async def test_cancel_drops_unpublished_offers(editor: Editor) -> None:
    await editor.add(D)

    stream = await editor.ok("POST", "/discard")

    assert shares(stream) == {A: 34, B: 33, C: 33}
    assert removed(stream) == []
    assert stream["dirty"] is False
    assert editor.keitaro.calls("PUT") == []


async def test_removed_offer_leaves_keitaro_but_stays_in_archive(editor: Editor) -> None:
    stream = await editor.remove(B)

    assert shares(stream) == {A: 50, C: 50}
    assert removed(stream) == [B]
    assert next(o for o in stream["offers"] if o["offer_id"] == B)["share"] == 0
    assert stream["dirty"] is True

    stream = await editor.publish()

    assert editor.in_keitaro() == {A: 50, C: 50}, "the offer is deleted, not left with share 0"
    assert removed(stream) == [B]
    assert stream["dirty"] is False


async def test_bring_back_returns_archived_offer(editor: Editor) -> None:
    await editor.remove(B)
    await editor.publish()

    stream = await editor.restore(B)

    assert shares(stream) == {A: 34, B: 33, C: 33}
    assert stream["dirty"] is True

    await editor.publish()
    assert editor.in_keitaro() == {A: 34, B: 33, C: 33}


async def test_cancel_undoes_removal_and_restoration(editor: Editor) -> None:
    await editor.remove(B)
    stream = await editor.ok("POST", "/discard")
    assert shares(stream) == {A: 34, B: 33, C: 33}

    await editor.remove(B)
    await editor.publish()
    await editor.restore(B)
    stream = await editor.ok("POST", "/discard")

    assert shares(stream) == {A: 50, C: 50}
    assert removed(stream) == [B]
    assert stream["dirty"] is False


async def test_removing_a_draft_offer_forgets_it(editor: Editor) -> None:
    await editor.add(D)

    stream = await editor.remove(D)

    assert shares(stream) == {A: 34, B: 33, C: 33}
    assert removed(stream) == []
    assert stream["dirty"] is False


async def test_offers_deleted_in_keitaro_become_removed_on_fetch(editor: Editor) -> None:
    editor.keitaro.set_offers(editor.stream_id, {A: 100})

    stream = await editor.fetch()

    assert shares(stream) == {A: 100}
    assert removed(stream) == [B, C]
    assert stream["dirty"] is False

    stream = await editor.restore(C)
    assert shares(stream) == {A: 50, C: 50}


async def test_fetch_discards_drafts_and_picks_up_new_offers(editor: Editor) -> None:
    await editor.add(D)
    editor.keitaro.set_offers(editor.stream_id, {A: 60, B: 40})

    stream = await editor.fetch()

    assert shares(stream) == {A: 60, B: 40}
    assert removed(stream) == [C]
    assert stream["dirty"] is False


async def test_pinned_share_is_kept_through_recalculation(editor: Editor) -> None:
    # Video scenario: four offers at 25%, one pinned, one removed and brought back.
    await editor.add(D)
    await editor.publish()
    stream = await editor.ok("PATCH", f"/offers/{C}", json={"pinned": True})
    assert stream["dirty"] is False, "pinning alone changes nothing in Keitaro"

    stream = await editor.remove(A)
    assert shares(stream) == {B: 38, C: 25, D: 37}

    stream = await editor.restore(A)
    assert shares(stream) == {A: 25, B: 25, C: 25, D: 25}

    await editor.remove(A)
    await editor.publish()
    assert editor.in_keitaro() == {B: 38, C: 25, D: 37}


async def test_share_set_by_hand_is_pinned_and_others_absorb_the_rest(editor: Editor) -> None:
    stream = await editor.ok("PATCH", f"/offers/{A}", json={"share": 70})

    assert shares(stream) == {A: 70, B: 15, C: 15}
    assert next(o for o in stream["offers"] if o["offer_id"] == A)["pinned"] is True

    stream = await editor.ok("PATCH", f"/offers/{A}", json={"pinned": False})
    assert shares(stream) == {A: 34, B: 33, C: 33}
    assert stream["dirty"] is False


async def test_operation_that_breaks_pinned_shares_is_refused(editor: Editor) -> None:
    await editor.ok("PATCH", f"/offers/{A}", json={"pinned": True})
    await editor.remove(B)

    response = await editor.call("DELETE", f"/offers/{C}")

    assert response.status_code == 409
    assert "Unpin" in response.json()["detail"]
    stream = (await editor.client.get(f"/api/campaigns/{editor.campaign_id}")).json()["streams"][1]
    assert shares(stream) == {A: 34, C: 66}, "a refused operation must not leave a trace"


async def test_push_is_refused_if_keitaro_changed_meanwhile(editor: Editor) -> None:
    await editor.add(D)
    editor.keitaro.set_offers(editor.stream_id, {A: 50, B: 50})

    response = await editor.call("POST", "/publish")

    assert response.status_code == 409
    assert "Fetch streams again" in response.json()["detail"]
    assert editor.in_keitaro() == {A: 50, B: 50}


async def test_invalid_edits_are_rejected(editor: Editor) -> None:
    assert (await editor.call("POST", "/offers", json={"offer_id": A})).status_code == 409
    assert (await editor.call("POST", "/offers", json={"offer_id": 1})).status_code == 422
    assert (await editor.call("DELETE", f"/offers/{D}")).status_code == 404
    assert (await editor.call("POST", f"/offers/{A}/restore")).status_code == 409
    assert (await editor.call("PATCH", f"/offers/{A}", json={})).status_code == 422
    assert (await editor.call("PATCH", f"/offers/{A}", json={"share": 0})).status_code == 422


async def test_geo_stream_cannot_be_edited(editor: Editor) -> None:
    campaign = (await editor.client.get(f"/api/campaigns/{editor.campaign_id}")).json()
    geo_stream_id = campaign["streams"][0]["id"]

    response = await editor.client.post(
        f"/api/streams/{geo_stream_id}/offers", json={"offer_id": A}
    )

    assert response.status_code == 409


async def test_unknown_campaign_and_stream(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/campaigns/999")).status_code == 404
    assert (await client.post("/api/campaigns/999/sync")).status_code == 404
    assert (await client.post("/api/streams/999/publish")).status_code == 404


async def test_offer_search(client: httpx.AsyncClient, keitaro: FakeKeitaro) -> None:
    by_name = (await client.get("/api/offers", params={"q": "miaflow"})).json()
    by_id = (await client.get("/api/offers", params={"q": "18004"})).json()

    assert [o["id"] for o in by_name] == [C]
    assert [o["id"] for o in by_id] == [D]
    assert len(keitaro.calls("GET", "/offers")) == 1, "the catalog is cached between keystrokes"
