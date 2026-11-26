"""Request and response models of the wrapper's own API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.countries import ISO_COUNTRY_CODES
from app.keitaro.schemas import KeitaroCampaign, KeitaroOffer
from app.models import Campaign, Stream, StreamOffer


class CampaignCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    geo: list[str] = Field(description='ISO country codes: ["AU", "MX"] or "AU, MX"')
    offer_id: int = Field(gt=0)

    @field_validator("geo", mode="before")
    @classmethod
    def _split_codes(cls, value: object) -> object:
        return value.replace(";", ",").split(",") if isinstance(value, str) else value

    @field_validator("geo")
    @classmethod
    def _normalize_codes(cls, value: list[str]) -> list[str]:
        codes = list(dict.fromkeys(code.strip().upper() for code in value if code.strip()))
        if not codes:
            raise ValueError("at least one country code is required")
        unknown = [code for code in codes if code not in ISO_COUNTRY_CODES]
        if unknown:
            raise ValueError(f"unknown country code(s): {', '.join(unknown)}")
        return codes


class OfferAdd(BaseModel):
    offer_id: int = Field(gt=0)


class OfferUpdate(BaseModel):
    pinned: bool | None = None
    share: int | None = Field(default=None, ge=1, le=100)

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if self.pinned is None and self.share is None:
            raise ValueError("pass pinned and/or share")
        return self


class OfferOut(BaseModel):
    id: int
    name: str
    countries: list[str]

    @classmethod
    def from_keitaro(cls, offer: KeitaroOffer) -> Self:
        return cls(id=offer.id, name=offer.name, countries=offer.country)


class CampaignSummary(BaseModel):
    id: int = Field(description="Keitaro campaign id")
    name: str
    alias: str
    state: str
    keitaro_url: str

    @classmethod
    def from_keitaro(cls, campaign: KeitaroCampaign, keitaro_url: str) -> Self:
        return cls(
            id=campaign.id,
            name=campaign.name,
            alias=campaign.alias,
            state=campaign.state,
            keitaro_url=keitaro_url,
        )


class StreamOfferOut(BaseModel):
    offer_id: int
    name: str
    status: str
    share: int
    pinned: bool
    published: bool = Field(description="Live in Keitaro as of the last fetch or push")

    @classmethod
    def from_model(cls, offer: StreamOffer) -> Self:
        return cls(
            offer_id=offer.offer_id,
            name=offer.offer_name,
            status=offer.status,
            share=offer.share,
            pinned=offer.pinned,
            published=offer.is_published,
        )


class StreamOut(BaseModel):
    id: int = Field(description="Keitaro stream id")
    name: str
    type: str
    position: int
    state: str
    editable: bool
    dirty: bool = Field(description="Has changes that are not pushed to Keitaro")
    offers: list[StreamOfferOut]

    @classmethod
    def from_model(cls, stream: Stream) -> Self:
        # Active offers first, the archive of removed ones below, as in the reference UI.
        offers = sorted(stream.offers, key=lambda offer: (not offer.is_active, offer.offer_id))
        return cls(
            id=stream.keitaro_id,
            name=stream.name,
            type=stream.type,
            position=stream.position,
            state=stream.state,
            editable=stream.editable,
            dirty=stream.dirty,
            offers=[StreamOfferOut.from_model(offer) for offer in offers],
        )


class CampaignDetail(CampaignSummary):
    synced_at: datetime
    streams: list[StreamOut]

    @classmethod
    def from_model(cls, campaign: Campaign, keitaro_url: str) -> Self:
        streams = sorted(campaign.streams, key=lambda stream: (stream.position, stream.keitaro_id))
        return cls(
            id=campaign.keitaro_id,
            name=campaign.name,
            alias=campaign.alias,
            state=campaign.state,
            keitaro_url=keitaro_url,
            synced_at=campaign.synced_at,
            streams=[StreamOut.from_model(stream) for stream in streams],
        )
