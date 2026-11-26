"""Local mirror of Keitaro campaigns plus the draft state of stream offers.

Keitaro stays the source of truth for what is live. The wrapper adds what Keitaro
cannot store: unpublished edits, the archive of removed offers and pinned shares.
"""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, MetaData, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

OFFERS_SCHEMA = "landings"  # Keitaro stream schema that carries offers


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class OfferStatus(enum.StrEnum):
    ACTIVE = "active"
    REMOVED = "removed"


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    keitaro_id: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(255))
    alias: Mapped[str] = mapped_column(String(255))
    state: Mapped[str] = mapped_column(String(32))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    streams: Mapped[list[Stream]] = relationship(
        back_populates="campaign",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class Stream(Base):
    __tablename__ = "streams"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    keitaro_id: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[str] = mapped_column(String(32))
    schema: Mapped[str] = mapped_column(String(32))
    position: Mapped[int]
    state: Mapped[str] = mapped_column(String(32))

    campaign: Mapped[Campaign] = relationship(back_populates="streams")
    offers: Mapped[list[StreamOffer]] = relationship(
        back_populates="stream",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def editable(self) -> bool:
        """Only streams that route to offers are edited here; the rest are shown as is."""
        return self.schema == OFFERS_SCHEMA

    @property
    def dirty(self) -> bool:
        return any(offer.dirty for offer in self.offers)

    @property
    def active_offers(self) -> list[StreamOffer]:
        return [offer for offer in self.offers if offer.is_active]

    def find_offer(self, offer_id: int) -> StreamOffer | None:
        return next((offer for offer in self.offers if offer.offer_id == offer_id), None)


class StreamOffer(Base):
    """An offer attached to a stream: the draft the user edits and its published snapshot.

    ``status``/``share`` are the draft. ``published_*`` is what Keitaro had at the last
    fetch or push; ``published_status`` is NULL for an offer that was never pushed.
    A row whose published status is ``removed`` is the archive entry behind "bring back".
    """

    __tablename__ = "stream_offers"
    __table_args__ = (UniqueConstraint("stream_id", "offer_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    stream_id: Mapped[int] = mapped_column(ForeignKey("streams.id", ondelete="CASCADE"), index=True)
    offer_id: Mapped[int]
    offer_name: Mapped[str] = mapped_column(String(512))

    status: Mapped[str] = mapped_column(String(16), default=OfferStatus.ACTIVE)
    share: Mapped[int] = mapped_column(default=0)
    pinned: Mapped[bool] = mapped_column(default=False)

    published_status: Mapped[str | None] = mapped_column(String(16), default=None)
    published_share: Mapped[int | None] = mapped_column(default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    stream: Mapped[Stream] = relationship(back_populates="offers")

    @property
    def is_active(self) -> bool:
        return self.status == OfferStatus.ACTIVE

    @property
    def is_published(self) -> bool:
        """True if the offer is live in Keitaro as of the last fetch or push."""
        return self.published_status == OfferStatus.ACTIVE

    @property
    def is_new(self) -> bool:
        return self.published_status is None

    @property
    def dirty(self) -> bool:
        if self.status != self.published_status:
            return True
        return self.is_active and self.share != self.published_share

    def remove(self) -> None:
        self.status = OfferStatus.REMOVED
        self.share = 0
        self.pinned = False

    def restore(self) -> None:
        self.status = OfferStatus.ACTIVE

    def mark_published(self, share: int) -> None:
        """Keitaro has this offer with the given share."""
        self.status = self.published_status = OfferStatus.ACTIVE
        self.share = self.published_share = share

    def mark_archived(self) -> None:
        """Keitaro no longer has this offer; keep it so it can be brought back."""
        self.remove()
        self.published_status = OfferStatus.REMOVED
        self.published_share = 0

    def revert(self) -> None:
        """Drop the draft and return to the published snapshot."""
        self.status = self.published_status
        self.share = self.published_share or 0
        if not self.is_active:
            self.pinned = False
