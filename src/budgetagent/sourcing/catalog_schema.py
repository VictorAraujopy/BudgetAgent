"""Shape of the store catalog read from Bling: the products the matching step can pick from.

Only active products with a price get here, so every product in a Catalog can
go into a quote at the price Bling has for it, in stock or not. The products
keep a fixed order: the LLM names a product by its line in that order.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CatalogProduct(BaseModel):
    """One active product of the store, with its Bling price."""

    model_config = ConfigDict(frozen=True)

    bling_id: int
    name: str
    code: str
    price: Decimal = Field(gt=0)


class Catalog(BaseModel):
    """Every product the matching step may pick, in a fixed order: line 1 is the first product."""

    model_config = ConfigDict(frozen=True)

    products: list[CatalogProduct]

    def product_at_line(self, line_number: int) -> CatalogProduct | None:
        """Return the product on this line, counting from 1, or None when the catalog has no such line."""
        if 1 <= line_number <= len(self.products):
            return self.products[line_number - 1]
        return None

    def find(self, bling_id: int) -> CatalogProduct | None:
        """Return the product with this Bling id, or None when the catalog has none."""
        for product in self.products:
            if product.bling_id == bling_id:
                return product
        return None
