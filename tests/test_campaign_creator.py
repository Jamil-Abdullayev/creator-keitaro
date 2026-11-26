import httpx

from tests.fake_keitaro import FakeKeitaro

PAYLOAD = {"name": "test_abdullayev_campaign1", "geo": "au", "offer_id": 18001}


async def test_creates_campaign_with_geo_and_offer_streams(
    client: httpx.AsyncClient, keitaro: FakeKeitaro
) -> None:
    response = await client.post("/api/campaigns", json=PAYLOAD)

    assert response.status_code == 201, response.text
    created = response.json()

    campaign = keitaro.campaigns[created["id"]]
    assert campaign["name"] == "test_abdullayev_campaign1"
    assert campaign["domain_id"] == 1813
    assert campaign["group_id"] == 10332
    assert campaign["traffic_source_id"] == 836
    assert len(campaign["alias"]) == 8

    geo_stream, offer_stream = keitaro.campaign_streams(campaign["id"])

    assert geo_stream["type"] == "regular"
    assert geo_stream["schema"] == "redirect"
    assert geo_stream["action_type"] == "http"
    assert geo_stream["action_payload"] == "https://google.com"
    assert geo_stream["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU"]}]

    assert offer_stream["type"] == "default"
    assert offer_stream["schema"] == "landings"
    assert keitaro.shares(offer_stream["id"]) == {18001: 100}
    assert geo_stream["position"] < offer_stream["position"]


async def test_created_campaign_is_ready_for_editing(client: httpx.AsyncClient) -> None:
    created = (await client.post("/api/campaigns", json=PAYLOAD)).json()

    assert created["keitaro_url"] == (
        f"https://keitaro.test/admin/#!/campaign.editor/{created['id']}"
    )
    geo_stream, offer_stream = created["streams"]
    assert geo_stream["editable"] is False
    assert geo_stream["offers"] == []
    assert offer_stream["editable"] is True
    assert offer_stream["dirty"] is False
    assert [(o["offer_id"], o["share"]) for o in offer_stream["offers"]] == [(18001, 100)]

    stored = await client.get(f"/api/campaigns/{created['id']}")
    assert stored.json()["streams"] == created["streams"]


async def test_geo_accepts_several_codes_and_normalizes_them(
    client: httpx.AsyncClient, keitaro: FakeKeitaro
) -> None:
    response = await client.post("/api/campaigns", json={**PAYLOAD, "geo": " mx, AU ,ro,mx"})

    assert response.status_code == 201
    geo_stream = keitaro.campaign_streams(response.json()["id"])[0]
    assert geo_stream["filters"][0]["payload"] == ["MX", "AU", "RO"]


async def test_unknown_country_is_rejected_before_touching_keitaro(
    client: httpx.AsyncClient, keitaro: FakeKeitaro
) -> None:
    for geo in ("XX", "AUS", "", ["AU", "ZZ"]):
        response = await client.post("/api/campaigns", json={**PAYLOAD, "geo": geo})
        assert response.status_code == 422, geo

    assert keitaro.requests == []


async def test_unknown_offer_is_rejected_before_creating_anything(
    client: httpx.AsyncClient, keitaro: FakeKeitaro
) -> None:
    response = await client.post("/api/campaigns", json={**PAYLOAD, "offer_id": 1})

    assert response.status_code == 422
    assert "Offer 1 does not exist" in response.json()["detail"]
    assert keitaro.calls("POST") == []


async def test_campaign_is_rolled_back_when_a_stream_cannot_be_created(
    client: httpx.AsyncClient, keitaro: FakeKeitaro
) -> None:
    keitaro.fail_stream_creation_at = 2

    response = await client.post("/api/campaigns", json=PAYLOAD)

    assert response.status_code == 502
    assert keitaro.campaigns == {}
    assert keitaro.streams == {}


async def test_lists_campaigns_from_keitaro(client: httpx.AsyncClient) -> None:
    first = (await client.post("/api/campaigns", json=PAYLOAD)).json()
    second = (await client.post("/api/campaigns", json={**PAYLOAD, "name": "test_two"})).json()

    listed = (await client.get("/api/campaigns")).json()

    assert [c["id"] for c in listed] == [second["id"], first["id"]]


async def test_wrong_api_key_is_reported_as_upstream_problem(keitaro: FakeKeitaro) -> None:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(_env_file=None, keitaro_api_key="wrong", database_url="sqlite+aiosqlite://")
    app = create_app(settings, keitaro_transport=keitaro)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://wrapper.test") as http:
        response = await http.get("/api/campaigns")

    assert response.status_code == 502
    assert "API key" in response.json()["detail"]
