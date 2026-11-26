"""Campaign creator: one campaign, a geo stream to Google and a stream to the offer."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import string
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import AppError, ConfigurationError
from app.keitaro.client import KeitaroClient
from app.keitaro.schemas import KeitaroRef
from app.models import OFFERS_SCHEMA, Campaign
from app.schemas import CampaignCreate
from app.services.catalog import OfferCatalog
from app.services.shares import TOTAL_SHARE
from app.services.sync import sync_campaign

logger = logging.getLogger(__name__)

_ALIAS_ALPHABET = string.ascii_letters + string.digits


def _generate_alias(length: int = 8) -> str:
    return "".join(secrets.choice(_ALIAS_ALPHABET) for _ in range(length))


def _pick(items: Sequence[KeitaroRef], name: str, kind: str, setting: str) -> KeitaroRef:
    for item in items:
        if item.name.casefold() == name.casefold():
            return item
    raise ConfigurationError(f'Keitaro has no {kind} named "{name}" (setting {setting})')


def _pick_domain(domains: Sequence[KeitaroRef], name: str | None) -> KeitaroRef:
    if name:
        return _pick(domains, name, "domain", "KEITARO_DOMAIN_NAME")
    active = [domain for domain in domains if domain.state == "active"]
    if not active:
        raise ConfigurationError("Keitaro has no active domain to attach the campaign to")
    return active[0]


async def create_campaign(
    session: AsyncSession,
    keitaro: KeitaroClient,
    catalog: OfferCatalog,
    settings: Settings,
    data: CampaignCreate,
) -> Campaign:
    # Everything that can be checked is checked before the first write to Keitaro.
    offer = await catalog.get(data.offer_id)
    domains, groups, sources = await asyncio.gather(
        keitaro.list_domains(),
        keitaro.list_campaign_groups(),
        keitaro.list_traffic_sources(),
    )
    domain = _pick_domain(domains, settings.keitaro_domain_name)
    group = _pick(groups, settings.keitaro_group_name, "campaign group", "KEITARO_GROUP_NAME")
    source = _pick(
        sources,
        settings.keitaro_traffic_source_name,
        "traffic source",
        "KEITARO_TRAFFIC_SOURCE_NAME",
    )

    campaign = await keitaro.create_campaign(
        {
            "name": data.name,
            "alias": _generate_alias(),
            "type": "position",
            "state": "active",
            "domain_id": domain.id,
            "group_id": group.id,
            "traffic_source_id": source.id,
        }
    )

    try:
        # Stream 1: visitors from the chosen countries go to Google.
        await keitaro.create_stream(
            {
                "campaign_id": campaign.id,
                "name": f"Geo {', '.join(data.geo)}",
                "type": "regular",
                "position": 1,
                "state": "active",
                "schema": "redirect",
                "action_type": "http",
                "action_payload": settings.geo_redirect_url,
                "filters": [{"name": "country", "mode": "accept", "payload": data.geo}],
            }
        )
        # Stream 2: everyone the first stream did not catch goes to the offer.
        await keitaro.create_stream(
            {
                "campaign_id": campaign.id,
                "name": "Offers",
                "type": "default",
                "position": 2,
                "state": "active",
                "schema": OFFERS_SCHEMA,
                "offers": [{"offer_id": offer.id, "share": TOTAL_SHARE, "state": "active"}],
            }
        )
    except AppError:
        # A campaign without its streams would take traffic nowhere: roll it back.
        logger.warning("Rolling back half-created campaign %s", campaign.id)
        with contextlib.suppress(AppError):
            await keitaro.delete_campaign(campaign.id)
        raise

    return await sync_campaign(session, keitaro, catalog, campaign.id)
