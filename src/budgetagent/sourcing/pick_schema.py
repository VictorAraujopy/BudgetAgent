"""Shape of the online picking step: the listings the LLM says are the item, and the one the code chose.

The LLM only names listings, by their number in the result list and their
title, and reads from the title how many units a listing holds (a kit of 10, a
50 m roll). It never sees a price: the code prices each confirmed listing for
the requested quantity, in whole listings, and chooses the cheapest believable
one. The field descriptions of the LLM's shapes also go to the LLM, as instructions.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing.offer_schema import OnlineOffer


class OfferPick(BaseModel):
    """One listing the LLM says is the requested item."""

    model_config = ConfigDict(extra="forbid")

    result_number: int = Field(description="Number of the listing in the list, copied digit by digit.")
    title: str = Field(description="Title of the listing, copied exactly as the list writes it.")
    units_per_listing: int = Field(
        ge=1,
        description="How many of the customer's units one listing holds: 1 for a single piece, otherwise the count written in the title.",
    )


class PickAnswer(BaseModel):
    """Every listing the LLM says is the requested item, exact ones apart from equivalents."""

    model_config = ConfigDict(extra="forbid")

    exact_offers: list[OfferPick] = Field(description="Listings of exactly the product asked for. Empty when there is none.")
    equivalent_offers: list[OfferPick] = Field(
        description=(
            "Listings of an equivalent: another brand or name with the same function and specification. "
            "Empty when there is none, and always empty when exact_offers has any listing."
        ),
    )
    similar_note: str | None = Field(
        description=(
            "Null when equivalent_offers is empty. Otherwise a short note in Brazilian Portuguese saying what "
            "replaces what, like 'Marca Y no lugar de marca X'."
        ),
    )


class OnlinePick(BaseModel):
    """A requested item and the listing chosen for it: the cheapest believable way to buy the quantity, among listings the LLM and the code agree on."""

    item: RequestedItem
    offer: OnlineOffer
    units_per_listing: int
    # Whole listings that cover the requested quantity: 3 m from 2 m rolls means buying 2 rolls.
    listings_to_buy: int
    # What those listings cost divided by the requested quantity, unrounded: the quote multiplies it by the quantity, then rounds.
    unit_price: Decimal
    similar_note: str | None


class PickResult(BaseModel):
    """What the online search found, and the items left for the owner to price by hand."""

    found: list[OnlinePick]
    not_found: list[RequestedItem]
