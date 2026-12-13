"""Tests for the order of the online search steps, with every step replaced."""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing import online_search
from budgetagent.sourcing.offer_schema import OnlineOffer
from budgetagent.sourcing.online_search import find_online
from budgetagent.sourcing.pick_schema import OnlinePick, PickAnswer, PickResult

API_KEY = SecretStr("test-serpapi-key")
SETTINGS = SimpleNamespace(serpapi_api_key=API_KEY)
TAPE_ITEM = RequestedItem(description="fita isolante", quantity=2, unit="UN", reference_url=None, notes=None)
RARE_ITEM = RequestedItem(description="peça que ninguém vende", quantity=1, unit="UN", reference_url=None, notes=None)
TAPE = OnlineOffer(title="Fita isolante 20 m", store="Loja Exemplo", price=Decimal("6.50"), link="https://www.google.com.br/search?ibp=oshop&q=fita")
ANSWER = PickAnswer(exact_offers=[], equivalent_offers=[], similar_note=None)
TAPE_PICK = OnlinePick(
    item=TAPE_ITEM, offer=TAPE, units_per_listing=1, listings_to_buy=2, unit_price=Decimal("6.50"), similar_note=None,
)


class RecordedSteps:
    """Stands in for the three steps: records each call; the rare item has no listings at all."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def search_offers(self, api_key: SecretStr, query: str) -> list[OnlineOffer]:
        """Record the search and return one listing, or none for the rare item."""
        self.calls.append(("search_offers", api_key, query))
        return [] if query == RARE_ITEM.description else [TAPE]

    def pick_offers(self, settings: object, item: RequestedItem, offers: list[OnlineOffer]) -> PickAnswer:
        """Record the LLM question and return a prepared answer."""
        self.calls.append(("pick_offers", settings, item, offers))
        return ANSWER

    def choose_offer(self, answer: PickAnswer, item: RequestedItem, offers: list[OnlineOffer]) -> OnlinePick | None:
        """Record the choice and return the tape listing."""
        self.calls.append(("choose_offer", answer, item, offers))
        return TAPE_PICK


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> RecordedSteps:
    """Replace the three steps for one test."""
    recorded_steps = RecordedSteps()
    for step_name in ("search_offers", "pick_offers", "choose_offer"):
        monkeypatch.setattr(online_search, step_name, getattr(recorded_steps, step_name))
    return recorded_steps


def test_each_item_is_searched_judged_and_chosen_in_order(steps: RecordedSteps) -> None:
    """Search with the item's description → LLM judges those listings → code chooses, item by item."""
    result = find_online(SETTINGS, [TAPE_ITEM])

    assert steps.calls == [
        ("search_offers", API_KEY, "fita isolante"),
        ("pick_offers", SETTINGS, TAPE_ITEM, [TAPE]),
        ("choose_offer", ANSWER, TAPE_ITEM, [TAPE]),
    ]
    assert result == PickResult(found=[TAPE_PICK], not_found=[])


def test_item_without_listings_skips_the_llm_and_is_left_for_the_owner(steps: RecordedSteps) -> None:
    """No listing at all: no LLM question, and the item goes to not_found while the others go on."""
    result = find_online(SETTINGS, [RARE_ITEM, TAPE_ITEM])

    assert [call[0] for call in steps.calls] == ["search_offers", "search_offers", "pick_offers", "choose_offer"]
    assert result == PickResult(found=[TAPE_PICK], not_found=[RARE_ITEM])


def test_no_items_means_no_search(steps: RecordedSteps) -> None:
    """Nothing left for the internet: no SerpApi search and no LLM question."""
    assert find_online(SETTINGS, []) == PickResult(found=[], not_found=[])
    assert steps.calls == []
