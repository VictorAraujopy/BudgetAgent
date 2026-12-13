"""Shape of the matching step: what the LLM picks for each item, and what the code confirmed.

The LLM only names products, by their line in the catalog list and their name.
Prices never pass through it: a confirmed match carries the CatalogProduct
taken from the catalog, so its price is the one Bling has. The field
descriptions of the LLM's shapes also go to the LLM, as instructions.
"""

from pydantic import BaseModel, ConfigDict, Field

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing.catalog_schema import CatalogProduct


class AnsweredMatch(BaseModel):
    """The LLM's pick for one requested item."""

    model_config = ConfigDict(extra="forbid")

    item_number: int = Field(description="Number of the requested item, as listed.")
    line_number: int | None = Field(
        description="Line number of the chosen catalog product, copied digit by digit. Null when no product in the catalog fits.",
    )
    product_name: str | None = Field(
        description="Name of the chosen product, copied exactly as the catalog writes it. Null when line_number is null.",
    )
    similar_note: str | None = Field(
        description=(
            "Null when the product is what the customer asked for. When it is an equivalent (another brand or name, "
            "same function and specification), a short note in Brazilian Portuguese saying what replaces what, "
            "like 'Marca Y no lugar de marca X'."
        ),
    )


class MatchAnswer(BaseModel):
    """Everything the LLM picked, one entry per requested item."""

    model_config = ConfigDict(extra="forbid")

    picks: list[AnsweredMatch] = Field(description="One entry per requested item, in the order the items are listed.")


class BlingMatch(BaseModel):
    """A requested item and the store product confirmed for it."""

    item: RequestedItem
    product: CatalogProduct
    similar_note: str | None


class MatchResult(BaseModel):
    """What the Bling search found, and the items left for the internet search."""

    found: list[BlingMatch]
    not_found: list[RequestedItem]
