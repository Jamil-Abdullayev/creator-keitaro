from fastapi import APIRouter

from app.api.deps import CatalogDep, KeitaroDep, SessionDep
from app.schemas import OfferAdd, OfferUpdate, StreamOut
from app.services import stream_editor

router = APIRouter(prefix="/streams/{stream_id}", tags=["streams"])


@router.post("/offers", summary="Add an offer to the draft and recalculate shares")
async def add_offer(
    stream_id: int, data: OfferAdd, session: SessionDep, catalog: CatalogDep
) -> StreamOut:
    stream = await stream_editor.add_offer(session, catalog, stream_id, data.offer_id)
    return StreamOut.from_model(stream)


@router.delete("/offers/{offer_id}", summary="Remove an offer (kept in the archive)")
async def remove_offer(stream_id: int, offer_id: int, session: SessionDep) -> StreamOut:
    stream = await stream_editor.remove_offer(session, stream_id, offer_id)
    return StreamOut.from_model(stream)


@router.post("/offers/{offer_id}/restore", summary="Bring a removed offer back")
async def restore_offer(stream_id: int, offer_id: int, session: SessionDep) -> StreamOut:
    stream = await stream_editor.restore_offer(session, stream_id, offer_id)
    return StreamOut.from_model(stream)


@router.patch("/offers/{offer_id}", summary="Pin/unpin a share or set it by hand")
async def update_offer(
    stream_id: int, offer_id: int, data: OfferUpdate, session: SessionDep
) -> StreamOut:
    stream = await stream_editor.update_offer(
        session, stream_id, offer_id, pinned=data.pinned, share=data.share
    )
    return StreamOut.from_model(stream)


@router.post("/publish", summary="Push the draft to Keitaro")
async def publish(stream_id: int, session: SessionDep, keitaro: KeitaroDep) -> StreamOut:
    stream = await stream_editor.publish(session, keitaro, stream_id)
    return StreamOut.from_model(stream)


@router.post("/discard", summary="Cancel unpublished changes")
async def discard(stream_id: int, session: SessionDep) -> StreamOut:
    stream = await stream_editor.discard(session, stream_id)
    return StreamOut.from_model(stream)
