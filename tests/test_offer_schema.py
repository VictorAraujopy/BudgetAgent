"""Tests for the shape of a Google Shopping listing."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from budgetagent.sourcing.offer_schema import OnlineOffer


def test_listing_without_a_store_is_valid() -> None:
    """Google leaves the store out of some listings."""
    offer = OnlineOffer(title="Fita isolante 20 m", store=None, price=Decimal("6.50"), link="https://www.google.com.br/search?ibp=oshop&prds=1")

    assert offer.store is None


@pytest.mark.parametrize("price", [Decimal("0"), Decimal("-1.00")])
def test_price_must_be_positive(price: Decimal) -> None:
    """A listing without a real price cannot go into a quote."""
    with pytest.raises(ValidationError):
        OnlineOffer(title="Fita isolante 20 m", store="Loja Exemplo", price=price, link="https://www.google.com.br/search?ibp=oshop&prds=1")
