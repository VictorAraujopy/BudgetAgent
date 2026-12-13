"""Shape of a product listing found on Google Shopping, as the search delivers it.

The price arrives from the search as a number and becomes a Decimal here, so the
quote never sees float rounding. The link opens the listing on Google Shopping,
where the store's own page is one click away.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OnlineOffer(BaseModel):
    """One product listing found on Google Shopping."""

    model_config = ConfigDict(frozen=True)

    title: str
    # Google leaves the store out of some listings.
    store: str | None
    price: Decimal = Field(gt=0)
    link: str
