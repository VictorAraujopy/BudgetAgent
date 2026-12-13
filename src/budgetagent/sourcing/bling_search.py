"""Search the store's Bling catalog for the requested items: the Bling half of sourcing.

Four steps, each feeding the next: a valid token, the catalog, the LLM's
picks, and the code's confirmation of each pick. Errors are not handled here:
they reach the pipeline, which leaves the email for the next cycle.
"""

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.settings import Settings
from budgetagent.sourcing.bling_auth import ensure_fresh_tokens
from budgetagent.sourcing.bling_client import fetch_catalog
from budgetagent.sourcing.match_schema import MatchResult
from budgetagent.sourcing.product_matcher import confirm_matches, pick_products


def find_in_bling(settings: Settings, items: list[RequestedItem]) -> MatchResult:
    """Find a store product for each item; the items without one are left for the internet search."""
    if not items:
        return MatchResult(found=[], not_found=[])
    tokens = ensure_fresh_tokens(settings)
    catalog = fetch_catalog(tokens.access_token)
    answer = pick_products(settings, items, catalog)
    return confirm_matches(answer, items, catalog)
