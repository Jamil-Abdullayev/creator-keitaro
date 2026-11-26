"""Share (weight) distribution between the offers of a stream.

Rules, as in the reference editor:
* shares of the active offers always add up to 100;
* pinned offers keep their share through any add/remove/restore;
* the rest of the 100% is split evenly between unpinned offers, whole percents only,
  the leftover percent points going to the first offers (100 / 3 -> 34, 33, 33).

When pins make that impossible the operation is refused instead of silently
rewriting a share the user asked to keep.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.errors import ConflictError

TOTAL_SHARE = 100


class Weighted(Protocol):
    share: int
    pinned: bool


class ShareDistributionError(ConflictError):
    pass


def split_evenly(total: int, parts: int) -> list[int]:
    base, extra = divmod(total, parts)
    return [base + 1 if index < extra else base for index in range(parts)]


def rebalance(active_offers: Sequence[Weighted]) -> None:
    """Recalculate shares of unpinned offers in place."""
    if not active_offers:
        return

    pinned_total = sum(offer.share for offer in active_offers if offer.pinned)
    free = [offer for offer in active_offers if not offer.pinned]
    remainder = TOTAL_SHARE - pinned_total

    if not free:
        if remainder != 0:
            raise ShareDistributionError(
                f"Pinned shares add up to {pinned_total}%, not {TOTAL_SHARE}%. "
                "Unpin an offer so the shares can be redistributed."
            )
        return

    if remainder < len(free):
        raise ShareDistributionError(
            f"Pinned shares take {pinned_total}%, which leaves too little for "
            f"{len(free)} unpinned offer(s). Unpin an offer or lower a pinned share."
        )

    for offer, share in zip(free, split_evenly(remainder, len(free)), strict=True):
        offer.share = share
