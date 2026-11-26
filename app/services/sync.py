"""Pulling the state of a campaign from Keitaro into the local mirror."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.keitaro.client import KeitaroClient
from app.keitaro.schemas import KeitaroStream, KeitaroStreamOffer
from app.models import Campaign, Stream, StreamOffer, utcnow
from app.services.catalog import OfferCatalog


async def sync_campaign(
    session: AsyncSession,
    keitaro: KeitaroClient,
    catalog: OfferCatalog,
    keitaro_campaign_id: int,
) -> Campaign:
    """Make the local mirror match Keitaro (the "Fetch streams from KT" button).

    Unpublished drafts are discarded. Offers the wrapper knew about that are gone
    from Keitaro are not deleted but archived as removed, so they can be brought back.
    """
    remote_campaign = await keitaro.get_campaign(keitaro_campaign_id)
    remote_streams = await keitaro.list_streams(keitaro_campaign_id)
    offer_names = await catalog.names(
        offer.offer_id for stream in remote_streams for offer in stream.offers
    )

    campaign = await session.scalar(
        select(Campaign).where(Campaign.keitaro_id == keitaro_campaign_id)
    )
    if campaign is None:
        # Collections are set explicitly: an async session cannot lazy-load them later.
        campaign = Campaign(keitaro_id=keitaro_campaign_id, streams=[])
        session.add(campaign)

    campaign.name = remote_campaign.name
    campaign.alias = remote_campaign.alias
    campaign.state = remote_campaign.state
    campaign.synced_at = utcnow()

    local_streams = {stream.keitaro_id: stream for stream in campaign.streams}
    for remote in remote_streams:
        stream = local_streams.pop(remote.id, None)
        if stream is None:
            stream = Stream(keitaro_id=remote.id, offers=[])
            campaign.streams.append(stream)
        _apply_remote_stream(stream, remote)
        apply_remote_offers(stream, remote.offers, offer_names)

    for deleted_in_keitaro in local_streams.values():
        campaign.streams.remove(deleted_in_keitaro)

    await session.commit()
    return campaign


def _apply_remote_stream(stream: Stream, remote: KeitaroStream) -> None:
    stream.name = remote.name
    stream.type = remote.type
    stream.schema = remote.schema_ or ""
    stream.position = remote.position
    stream.state = remote.state


def apply_remote_offers(
    stream: Stream,
    remote_offers: Iterable[KeitaroStreamOffer],
    offer_names: Mapping[int, str],
) -> None:
    """Reconcile local offer rows with the offer set Keitaro reports for the stream."""
    remote_shares = {offer.offer_id: offer.share for offer in remote_offers}

    for local in list(stream.offers):
        if local.offer_id in remote_shares:
            local.mark_published(remote_shares.pop(local.offer_id))
            local.offer_name = offer_names.get(local.offer_id, local.offer_name)
        elif local.is_new:
            stream.offers.remove(local)  # a draft that never reached Keitaro
        else:
            local.mark_archived()

    for offer_id, share in remote_shares.items():
        offer = StreamOffer(
            offer_id=offer_id,
            offer_name=offer_names.get(offer_id, f"Offer {offer_id}"),
            pinned=False,
        )
        offer.mark_published(share)
        stream.offers.append(offer)
