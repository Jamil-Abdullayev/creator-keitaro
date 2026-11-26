from dataclasses import dataclass

import pytest

from app.services.shares import ShareDistributionError, rebalance, split_evenly


@dataclass
class Offer:
    share: int = 0
    pinned: bool = False


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        (1, [100]),
        (2, [50, 50]),
        (3, [34, 33, 33]),
        (4, [25, 25, 25, 25]),
        (6, [17, 17, 17, 17, 16, 16]),
        (7, [15, 15, 14, 14, 14, 14, 14]),
    ],
)
def test_split_evenly_always_sums_to_total(parts: int, expected: list[int]) -> None:
    assert split_evenly(100, parts) == expected
    assert sum(expected) == 100


def test_rebalance_splits_between_unpinned_offers() -> None:
    offers = [Offer(), Offer(), Offer()]
    rebalance(offers)
    assert [o.share for o in offers] == [34, 33, 33]


def test_pinned_share_survives_rebalance() -> None:
    # The case from the reference video: 25% pinned, the other two share the remaining 75%.
    offers = [Offer(), Offer(), Offer(share=25, pinned=True)]
    rebalance(offers)
    assert [o.share for o in offers] == [38, 37, 25]


def test_no_active_offers_is_fine() -> None:
    rebalance([])


def test_all_pinned_must_add_up_to_100() -> None:
    rebalance([Offer(share=60, pinned=True), Offer(share=40, pinned=True)])
    with pytest.raises(ShareDistributionError, match="add up to 25%"):
        rebalance([Offer(share=25, pinned=True)])


def test_pins_must_leave_room_for_unpinned_offers() -> None:
    offers = [Offer(share=99, pinned=True), Offer(), Offer()]
    with pytest.raises(ShareDistributionError, match="leaves too little"):
        rebalance(offers)
