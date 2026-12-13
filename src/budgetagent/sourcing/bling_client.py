"""Read the store catalog from the Bling API, with GET requests only.

Bling allows 3 requests per second per account, so every request waits a
little before going out. Categories are not read: the product list does not
bring them, listing each category costs requests, and most products have none.
"""

import time
from decimal import Decimal

import httpx
from pydantic import SecretStr

from budgetagent.sourcing.catalog_schema import Catalog, CatalogProduct

BLING_API_URL = "https://api.bling.com.br/Api/v3"
# Same header the token requests send: the account works with JWT tokens.
JWT_HEADERS = {"enable-jwt": "1"}
PAGE_SIZE = 100
# Bling's "criterio" filter: 2 means active products only.
ACTIVE_PRODUCTS = 2
# The limit is 3 requests per second (0.34 s apart); 0.4 s leaves some room.
SECONDS_BETWEEN_REQUESTS = 0.4
# The limit is per account, shared with any other app the store uses, so a 429 may happen and pass.
RATE_LIMITED_STATUS = 429
ATTEMPTS_WHEN_RATE_LIMITED = 3
SECONDS_AFTER_RATE_LIMIT = 2
REQUEST_TIMEOUT_SECONDS = 30
ERROR_BODY_PREVIEW_LENGTH = 300


class BlingRequestError(RuntimeError):
    """Bling did not answer a read; trying again in the next cycle may work."""


def fetch_catalog(access_token: SecretStr) -> Catalog:
    """Read every active product with a price, in alphabetical order."""
    raw_products = fetch_all_pages(access_token, "/produtos", {"criterio": ACTIVE_PRODUCTS})
    return build_catalog(raw_products)


def build_catalog(raw_products: list[dict]) -> Catalog:
    """Keep the products with a price, sorted by name so similar products sit together in the LLM's list."""
    priced_products = [catalog_product_from(raw_product) for raw_product in raw_products if raw_product["preco"] > 0]
    return Catalog(products=sorted(priced_products, key=lambda product: product.name.casefold()))


def catalog_product_from(raw_product: dict) -> CatalogProduct:
    """Turn one product from Bling's list into a catalog product."""
    return CatalogProduct(
        bling_id=raw_product["id"],
        name=raw_product["nome"],
        code=raw_product["codigo"] or "",
        # Bling sends the price as a JSON number; going through str keeps 12.9 as 12.9, not 12.9000000000000003.
        price=Decimal(str(raw_product["preco"])),
    )


def fetch_all_pages(access_token: SecretStr, path: str, filters: dict[str, int]) -> list[dict]:
    """GET every page of a Bling list and return all its items."""
    all_items: list[dict] = []
    page_number = 1
    while True:
        page_items = fetch_page(access_token, path, {**filters, "pagina": page_number, "limite": PAGE_SIZE})
        all_items.extend(page_items)
        # A page shorter than PAGE_SIZE is the last one: no need to ask for the empty page after it.
        if len(page_items) < PAGE_SIZE:
            return all_items
        page_number += 1


def fetch_page(access_token: SecretStr, path: str, query: dict[str, int]) -> list[dict]:
    """GET one page of a Bling list and return its items."""
    response = get_within_rate_limit(access_token, path, query)
    if not response.is_success:
        raise BlingRequestError(f"Bling answered {response.status_code} to GET {path}: {response.text[:ERROR_BODY_PREVIEW_LENGTH]}")
    return response.json()["data"]


def get_within_rate_limit(access_token: SecretStr, path: str, query: dict[str, int]) -> httpx.Response:
    """GET from Bling after a short pause, waiting and trying again while Bling says the limit was hit."""
    for _ in range(ATTEMPTS_WHEN_RATE_LIMITED):
        time.sleep(SECONDS_BETWEEN_REQUESTS)
        response = send_get(access_token, path, query)
        if response.status_code != RATE_LIMITED_STATUS:
            return response
        time.sleep(SECONDS_AFTER_RATE_LIMIT)
    return response


def send_get(access_token: SecretStr, path: str, query: dict[str, int]) -> httpx.Response:
    """Send one authenticated GET to the Bling API."""
    headers = {"Authorization": f"Bearer {access_token.get_secret_value()}", **JWT_HEADERS}
    try:
        return httpx.get(f"{BLING_API_URL}{path}", params=query, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
    except httpx.HTTPError as network_error:
        raise BlingRequestError(f"Bling unreachable on GET {path}: {network_error}") from network_error
