"""Find a price online for the items the store does not carry: search, ask the LLM, choose with code.

Each item gets its own search and its own LLM question: the listings of one
item say nothing about another, so one question per item keeps each prompt
short and about one thing. Errors (SerpApi down, every model failing) go up to
the pipeline, and the email is tried again in the next cycle.
"""

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.settings import Settings
from budgetagent.sourcing.offer_picker import choose_offer, pick_offers
from budgetagent.sourcing.pick_schema import OnlinePick, PickResult
from budgetagent.sourcing.serpapi_client import search_offers


def find_online(settings: Settings, items: list[RequestedItem]) -> PickResult:
    """Look for each item online; the ones without a confirmed listing are left for the owner to price by hand."""
    found: list[OnlinePick] = []
    not_found: list[RequestedItem] = []
    for item in items:
        pick = find_offer_for(settings, item)
        if pick is None:
            not_found.append(item)
        else:
            found.append(pick)
    return PickResult(found=found, not_found=not_found)


def find_offer_for(settings: Settings, item: RequestedItem) -> OnlinePick | None:
    """Search Google Shopping for one item, ask which listings are it, and choose the cheapest confirmed one."""
    offers = search_offers(settings.serpapi_api_key, item.description)
    if not offers:
        return None
    answer = pick_offers(settings, item, offers)
    return choose_offer(answer, item, offers)
