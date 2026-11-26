"""Editing the offers of a stream.

Every edit only changes the local draft. Keitaro is touched by ``publish`` alone,
and ``discard`` returns the draft to the last published state.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ConflictError, NotFoundError
from app.keitaro.client import KeitaroClient
from app.keitaro.schemas import KeitaroStreamOffer
from app.models import OfferStatus, Stream, StreamOffer
from app.services.catalog import OfferCatalog
from app.services.shares import rebalance
from app.services.sync import apply_remote_offers


async def get_stream(session: AsyncSession, keitaro_stream_id: int) -> Stream:
    stream = await session.scalar(select(Stream).where(Stream.keitaro_id == keitaro_stream_id))
    if stream is None:
        raise NotFoundError(
            f"Stream {keitaro_stream_id} is not known to the wrapper. Fetch streams first."
        )
    return stream


async def get_editable_stream(session: AsyncSession, keitaro_stream_id: int) -> Stream:
    stream = await get_stream(session, keitaro_stream_id)
    if not stream.editable:
        raise ConflictError(
            f'Stream "{stream.name}" does not route to offers and is managed in Keitaro'
        )
    return stream


def _get_offer(stream: Stream, offer_id: int) -> StreamOffer:
    offer = stream.find_offer(offer_id)
    if offer is None:
        raise NotFoundError(f'Offer {offer_id} is not in stream "{stream.name}"')
    return offer


async def add_offer(
    session: AsyncSession, catalog: OfferCatalog, keitaro_stream_id: int, offer_id: int
) -> Stream:
    stream = await get_editable_stream(session, keitaro_stream_id)

    existing = stream.find_offer(offer_id)
    if existing is not None and existing.is_active:
        raise ConflictError(f"Offer {offer_id} is already in the stream")

    if existing is not None:
        existing.restore()  # adding an archived offer is the same as bringing it back
    else:
        offer = await catalog.get(offer_id)
        stream.offers.append(
            StreamOffer(
                offer_id=offer.id,
                offer_name=offer.name,
                status=OfferStatus.ACTIVE,
                share=0,
                pinned=False,
            )
        )

    rebalance(stream.active_offers)
    await session.commit()
    return stream


async def remove_offer(session: AsyncSession, keitaro_stream_id: int, offer_id: int) -> Stream:
    stream = await get_editable_stream(session, keitaro_stream_id)
    offer = _get_offer(stream, offer_id)
    if not offer.is_active:
        raise ConflictError(f"Offer {offer_id} is already removed")

    if offer.is_new:
        stream.offers.remove(offer)  # never published: nothing to archive
    else:
        offer.remove()

    rebalance(stream.active_offers)
    await session.commit()
    return stream


async def restore_offer(session: AsyncSession, keitaro_stream_id: int, offer_id: int) -> Stream:
    stream = await get_editable_stream(session, keitaro_stream_id)
    offer = _get_offer(stream, offer_id)
    if offer.is_active:
        raise ConflictError(f"Offer {offer_id} is not removed")

    offer.restore()
    rebalance(stream.active_offers)
    await session.commit()
    return stream


async def update_offer(
    session: AsyncSession,
    keitaro_stream_id: int,
    offer_id: int,
    *,
    pinned: bool | None,
    share: int | None,
) -> Stream:
    """Pin/unpin a share, or set it by hand (a hand-set share is pinned by definition)."""
    stream = await get_editable_stream(session, keitaro_stream_id)
    offer = _get_offer(stream, offer_id)
    if not offer.is_active:
        raise ConflictError("A removed offer has no share. Bring it back first.")

    if share is not None:
        offer.share = share
        offer.pinned = True
    if pinned is not None:
        offer.pinned = pinned

    rebalance(stream.active_offers)
    await session.commit()
    return stream


async def discard(session: AsyncSession, keitaro_stream_id: int) -> Stream:
    stream = await get_editable_stream(session, keitaro_stream_id)
    for offer in list(stream.offers):
        if offer.is_new:
            stream.offers.remove(offer)
        else:
            offer.revert()
    await session.commit()
    return stream


async def publish(session: AsyncSession, keitaro: KeitaroClient, keitaro_stream_id: int) -> Stream:
    stream = await get_editable_stream(session, keitaro_stream_id)
    if not stream.dirty:
        return stream

    await _ensure_not_changed_in_keitaro(keitaro, stream)

    desired = [
        KeitaroStreamOffer(offer_id=offer.offer_id, share=offer.share)
        for offer in stream.active_offers
    ]
    remote = await keitaro.replace_stream_offers(stream.keitaro_id, desired)

    # Keitaro's answer becomes the new published snapshot; offers removed here go to the archive.
    names = {offer.offer_id: offer.offer_name for offer in stream.offers}
    apply_remote_offers(stream, remote.offers, names)
    await session.commit()
    return stream


async def _ensure_not_changed_in_keitaro(keitaro: KeitaroClient, stream: Stream) -> None:
    """PUT replaces the whole offer set, so pushing over someone else's edit would lose it."""
    remote = await keitaro.get_stream(stream.keitaro_id)
    in_keitaro = {offer.offer_id: offer.share for offer in remote.offers}
    last_seen = {
        offer.offer_id: offer.published_share for offer in stream.offers if offer.is_published
    }
    if in_keitaro != last_seen:
        raise ConflictError(
            f'Stream "{stream.name}" was changed in Keitaro since the last fetch. '
            "Fetch streams again and re-apply your changes."
        )
