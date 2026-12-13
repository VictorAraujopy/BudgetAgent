"""Search Google Shopping in Brazil through SerpApi, with GET requests only.

SerpApi takes its key only inside the URL (api_key=...), so nothing here may
print or raise a URL: httpx error messages can carry it, and are never passed
on. Only the item's description is searched; customer data never goes out.
A search with no results is not an error: it comes back as an empty list.
"""

from decimal import Decimal

import httpx
from pydantic import SecretStr

from budgetagent.sourcing.offer_schema import OnlineOffer

SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
# Google Shopping as seen from Brazil: Brazilian stores, prices in reais, titles in Portuguese.
BRAZIL_SHOPPING_SEARCH = {
    "engine": "google_shopping",
    "gl": "br",
    "hl": "pt-br",
    "google_domain": "google.com.br",
    "location": "Brazil",
}
# The slowest of the 20 test searches took 5.7 s.
REQUEST_TIMEOUT_SECONDS = 30
ERROR_MESSAGE_PREVIEW_LENGTH = 300


class SerpApiRequestError(RuntimeError):
    """SerpApi did not answer a search; trying again in the next cycle may work."""


def search_offers(api_key: SecretStr, query: str) -> list[OnlineOffer]:
    """Search Google Shopping in Brazil and return the usable listings, in Google's order."""
    raw_results = send_search(api_key, query)
    return usable_offers(raw_results)


def usable_offers(raw_results: list[dict]) -> list[OnlineOffer]:
    """Drop used products, listings without a price and repeated listings."""
    offers: list[OnlineOffer] = []
    for raw_result in raw_results:
        if raw_result.get("second_hand_condition") or not raw_result.get("extracted_price"):
            continue
        offer = offer_from(raw_result)
        if offer not in offers:
            offers.append(offer)
    return offers


def offer_from(raw_result: dict) -> OnlineOffer:
    """Turn one Google Shopping result into a listing."""
    return OnlineOffer(
        title=raw_result["title"],
        store=raw_result.get("source"),
        # SerpApi sends the price as a JSON number; going through str keeps 12.9 as 12.9, not 12.9000000000000003.
        price=Decimal(str(raw_result["extracted_price"])),
        link=raw_result["product_link"],
    )


def send_search(api_key: SecretStr, query: str) -> list[dict]:
    """Send one Google Shopping search to SerpApi and return its raw results."""
    params = {**BRAZIL_SHOPPING_SEARCH, "q": query, "api_key": api_key.get_secret_value()}
    try:
        response = httpx.get(SERPAPI_SEARCH_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    except httpx.HTTPError as network_error:
        # The error may hold the URL, and with it the key: report only its kind, and drop it from the traceback.
        raise SerpApiRequestError(f"SerpApi unreachable: {type(network_error).__name__}") from None
    if not response.is_success:
        raise SerpApiRequestError(f"SerpApi answered {response.status_code}: {error_message(response)}")
    # A search Google has no results for still answers 200, with an error message and no shopping_results.
    return response.json().get("shopping_results", [])


def error_message(response: httpx.Response) -> str:
    """Return the error SerpApi explains in its JSON, or the start of the body when it is not JSON."""
    try:
        return str(response.json().get("error"))[:ERROR_MESSAGE_PREVIEW_LENGTH]
    except ValueError:
        return response.text[:ERROR_MESSAGE_PREVIEW_LENGTH]
