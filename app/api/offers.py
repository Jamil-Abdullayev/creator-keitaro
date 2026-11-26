from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CatalogDep
from app.schemas import OfferOut

router = APIRouter(prefix="/offers", tags=["offers"])


@router.get("", summary="Offer search for the autocomplete (by name or id)")
async def search_offers(
    catalog: CatalogDep,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[OfferOut]:
    return [OfferOut.from_keitaro(offer) for offer in await catalog.search(q, limit)]
