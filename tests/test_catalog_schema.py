"""Tests for the catalog shape, with invented products."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from budgetagent.sourcing.catalog_schema import Catalog, CatalogProduct


def invented_product(bling_id: int, price: str = "10.50") -> CatalogProduct:
    """Return a catalog product with invented data."""
    return CatalogProduct(bling_id=bling_id, name=f"PRODUTO {bling_id}", code=f"C{bling_id}", price=Decimal(price))


CATALOG = Catalog(products=[invented_product(101), invented_product(202, price="7.90")])


def test_product_at_line_counts_from_one() -> None:
    """Line 1 is the first product and line 2 the second, the way the LLM reads the list."""
    assert CATALOG.product_at_line(1) == invented_product(101)
    assert CATALOG.product_at_line(2) == invented_product(202, price="7.90")


@pytest.mark.parametrize("line_number", [0, -1, 3])
def test_a_line_the_catalog_does_not_have_gives_none(line_number: int) -> None:
    """Line 0, a negative line or one past the end is never some other product."""
    assert CATALOG.product_at_line(line_number) is None


def test_find_returns_the_product_with_the_id() -> None:
    """A known Bling id gives back that product, price included."""
    found_product = CATALOG.find(202)

    assert found_product is not None
    assert found_product.price == Decimal("7.90")


def test_find_returns_none_for_an_unknown_id() -> None:
    """An id the catalog does not have gives None, never another product."""
    assert CATALOG.find(999) is None


@pytest.mark.parametrize("price", ["0", "-1.00"])
def test_a_product_without_a_positive_price_is_refused(price: str) -> None:
    """Only priced products can be in the catalog, so a quote never gets a zero price from it."""
    with pytest.raises(ValidationError):
        invented_product(101, price=price)
