"""Tests for building the quote from search results, with invented products and listings."""

from datetime import date
from decimal import Decimal

from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.sourcing.catalog_schema import CatalogProduct
from budgetagent.sourcing.match_schema import BlingMatch, MatchResult
from budgetagent.sourcing.offer_schema import OnlineOffer
from budgetagent.sourcing.pick_schema import OnlinePick, PickResult
from budgetagent.sourcing.quote_builder import build_quote, sale_price
from budgetagent.sourcing.quote_schema import OnlineSource, PriceSource, Quote, UnpricedItem


def requested(description: str, quantity: float | None = 2) -> RequestedItem:
    """Return an invented requested item."""
    return RequestedItem(description=description, quantity=quantity, unit="UN", reference_url=None, notes=None)


# In the customer's order: the tape comes first, but it is found online.
TAPE = requested("fita isolante 20m")
BREAKER = requested("disjuntor 20A")
GLUE = requested("cola instantânea", quantity=None)
SCREW = requested("parafuso que ninguém vende")
REQUEST = QuoteRequest(
    is_customer_quote_request=True,
    suspicious_instructions=[],
    billing_cnpj="12345678000190",
    delivery_address="Rua Exemplo, 10",
    notes=None,
    items=[TAPE, BREAKER, GLUE, SCREW],
)
BREAKER_PRODUCT = CatalogProduct(bling_id=1, name="DISJUNTOR DIN 20A", code="", price=Decimal("18.90"))
GLUE_PRODUCT = CatalogProduct(bling_id=2, name="COLA TEK BOND 20G", code="7793", price=Decimal("9.5"))
BLING_RESULT = MatchResult(
    found=[
        BlingMatch(item=BREAKER, product=BREAKER_PRODUCT, similar_note=None),
        BlingMatch(item=GLUE, product=GLUE_PRODUCT, similar_note="Tek Bond no lugar de Super Bonder"),
    ],
    not_found=[TAPE, SCREW],
)
TAPE_LISTING = OnlineOffer(title="Kit 10 Fitas Isolantes 20m", store="Loja Exemplo", price=Decimal("59.00"), link="https://exemplo.com/1")
ONLINE_RESULT = PickResult(
    found=[OnlinePick(item=TAPE, offer=TAPE_LISTING, units_per_listing=10, listings_to_buy=1, unit_price=Decimal("29.5"), similar_note=None)],
    not_found=[SCREW],
)


def quote_with_markup(markup_percent: str) -> Quote:
    """Build the test quote with this markup over online costs."""
    return build_quote(
        issued_on=date(2026, 12, 14),
        customer_email="compras@exemplo.com.br",
        quote_request=REQUEST,
        bling_result=BLING_RESULT,
        online_result=ONLINE_RESULT,
        markup_percent=Decimal(markup_percent),
    )


def test_lines_follow_the_customers_order_and_unpriced_items_stay_out() -> None:
    quote = quote_with_markup("30")

    assert [line.requested_description for line in quote.lines] == [TAPE.description, BREAKER.description, GLUE.description]
    assert quote.unpriced_items == [UnpricedItem(description=SCREW.description, quantity=Decimal(2), unit="UN")]


def test_online_line_has_the_markup_and_the_customers_description() -> None:
    tape_line = quote_with_markup("30").lines[0]

    assert tape_line.price_source == PriceSource.ONLINE
    assert tape_line.unit_price == Decimal("38.35")
    assert tape_line.description == "fita isolante 20m"
    assert tape_line.product_code is None


def test_online_line_keeps_where_its_price_was_seen() -> None:
    tape_line = quote_with_markup("30").lines[0]

    assert tape_line.online_source == OnlineSource(
        store="Loja Exemplo",
        listing_title="Kit 10 Fitas Isolantes 20m",
        listing_url="https://exemplo.com/1",
        listing_price=Decimal("59.00"),
        units_per_listing=10,
        listings_to_buy=1,
        unit_cost=Decimal("29.5"),
    )


def test_bling_line_keeps_the_bling_price_and_name_whatever_the_markup() -> None:
    breaker_line = quote_with_markup("30").lines[1]

    assert breaker_line.price_source == PriceSource.BLING
    assert breaker_line.unit_price == Decimal("18.90")
    assert breaker_line.description == "DISJUNTOR DIN 20A"
    assert breaker_line.product_code is None
    assert breaker_line.online_source is None
    assert breaker_line.requested_description == "disjuntor 20A"


def test_bling_line_keeps_code_and_similar_note_and_quotes_one_unit_when_no_quantity_is_given() -> None:
    glue_line = quote_with_markup("30").lines[2]

    assert glue_line.product_code == "7793"
    assert glue_line.similar_note == "Tek Bond no lugar de Super Bonder"
    assert glue_line.quantity == Decimal(1)
    assert glue_line.unit_price == Decimal("9.50")


def test_customer_details_come_from_the_request() -> None:
    quote = quote_with_markup("30")

    assert quote.billing_cnpj == "12345678000190"
    assert quote.delivery_address == "Rua Exemplo, 10"
    assert quote.customer_email == "compras@exemplo.com.br"


def test_quote_keeps_the_markup_it_was_built_with() -> None:
    assert quote_with_markup("45").markup_percent == Decimal("45")


def test_sale_price_rounds_to_cents_after_the_markup() -> None:
    assert sale_price(Decimal("100"), Decimal("30")) == Decimal("130.00")
    assert sale_price(Decimal("10") / 3, Decimal("30")) == Decimal("4.33")
    assert sale_price(Decimal("29.5"), Decimal("0")) == Decimal("29.50")

