"""Build the quote from what the searches found: Bling products at the store's price, online items at cost plus markup.

The lines follow the order of the customer's email, so the customer can check the
quote against the request line by line. Online lines carry the customer's own
description: the listing title is the seller's ad, and a kit's title ("Kit 10
discos") would contradict a line priced per unit. The listing itself goes with
the line as its source, for the owner to see where the price was seen.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.sourcing.match_schema import BlingMatch, MatchResult
from budgetagent.sourcing.offer_picker import requested_quantity
from budgetagent.sourcing.pick_schema import OnlinePick, PickResult
from budgetagent.sourcing.quote_schema import OnlineSource, PriceSource, Quote, QuoteLine, UnpricedItem, to_cents


class PricedItem(NamedTuple):
    """A requested item and the quote line that prices it, kept together to sort the lines by the request."""

    item: RequestedItem
    line: QuoteLine


def build_quote(
    *,
    issued_on: date,
    customer_email: str,
    quote_request: QuoteRequest,
    bling_result: MatchResult,
    online_result: PickResult,
    markup_percent: Decimal,
) -> Quote:
    """Turn the search results into a quote, with the lines in the order the customer asked for them."""
    bling_priced = [PricedItem(match.item, bling_line(match)) for match in bling_result.found]
    online_priced = [PricedItem(pick.item, online_line(pick, markup_percent)) for pick in online_result.found]
    lines = in_request_order(bling_priced + online_priced, quote_request.items)
    return Quote(
        issued_on=issued_on,
        customer_email=customer_email,
        billing_cnpj=quote_request.billing_cnpj,
        delivery_address=quote_request.delivery_address,
        markup_percent=markup_percent,
        lines=lines,
        unpriced_items=[unpriced_item(item) for item in online_result.not_found],
    )


def bling_line(match: BlingMatch) -> QuoteLine:
    """Quote a store product under its catalog name, at the price Bling has for it."""
    # Bling leaves the code blank for most of the store's products.
    product_code = match.product.code if match.product.code else None
    return QuoteLine(
        requested_description=match.item.description,
        description=match.product.name,
        product_code=product_code,
        unit=match.item.unit,
        quantity=requested_quantity(match.item),
        unit_price=to_cents(match.product.price),
        similar_note=match.similar_note,
        price_source=PriceSource.BLING,
        online_source=None,
    )


def online_line(pick: OnlinePick, markup_percent: Decimal) -> QuoteLine:
    """Quote an online item under the customer's description, at its cost plus the markup."""
    return QuoteLine(
        requested_description=pick.item.description,
        description=pick.item.description,
        product_code=None,
        unit=pick.item.unit,
        quantity=requested_quantity(pick.item),
        unit_price=sale_price(pick.unit_price, markup_percent),
        similar_note=pick.similar_note,
        price_source=PriceSource.ONLINE,
        online_source=online_source_of(pick),
    )


def online_source_of(pick: OnlinePick) -> OnlineSource:
    """Keep the listing the price came from and how the cost of one unit came out of it."""
    return OnlineSource(
        store=pick.offer.store,
        listing_title=pick.offer.title,
        listing_url=pick.offer.link,
        listing_price=pick.offer.price,
        units_per_listing=pick.units_per_listing,
        listings_to_buy=pick.listings_to_buy,
        unit_cost=pick.unit_price,
    )


def unpriced_item(item: RequestedItem) -> UnpricedItem:
    """Keep an item no search found, with the quantity a line would have, for the owner to price by hand."""
    return UnpricedItem(description=item.description, quantity=requested_quantity(item), unit=item.unit)


def sale_price(unit_cost: Decimal, markup_percent: Decimal) -> Decimal:
    """Add the markup to a unit cost and round to cents: 30 percent over R$ 100,00 is R$ 130,00."""
    markup_factor = 1 + markup_percent / 100
    return to_cents(unit_cost * markup_factor)


def in_request_order(priced_items: list[PricedItem], request_items: list[RequestedItem]) -> list[QuoteLine]:
    """Sort the lines by where their item sits in the customer's request."""
    sorted_priced_items = sorted(priced_items, key=lambda priced: request_items.index(priced.item))
    return [priced.line for priced in sorted_priced_items]
