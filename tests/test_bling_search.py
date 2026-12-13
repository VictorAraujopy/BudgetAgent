"""Tests for the order of the Bling search steps, with every step replaced."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing import bling_search
from budgetagent.sourcing.bling_auth import BlingTokens
from budgetagent.sourcing.bling_search import find_in_bling
from budgetagent.sourcing.catalog_schema import Catalog, CatalogProduct
from budgetagent.sourcing.match_schema import MatchAnswer, MatchResult

SETTINGS = object()
TOKENS = BlingTokens(access_token="test-access", refresh_token="test-refresh", access_token_expires_at=datetime.now(UTC) + timedelta(hours=6))
CATALOG = Catalog(products=[CatalogProduct(bling_id=1, name="FITA ISOLANTE 20M", code="", price=Decimal("6.50"))])
ANSWER = MatchAnswer(picks=[])
ITEMS = [RequestedItem(description="fita isolante", quantity=2, unit="UN", reference_url=None, notes=None)]
RESULT = MatchResult(found=[], not_found=ITEMS)


class RecordedSteps:
    """Stands in for the four steps: records each call and hands back a prepared value."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def ensure_fresh_tokens(self, settings: object) -> BlingTokens:
        """Record the call to ensure_fresh_tokens and return its prepared value."""
        self.calls.append(("ensure_fresh_tokens", settings))
        return TOKENS

    def fetch_catalog(self, access_token: object) -> Catalog:
        """Record the call to fetch_catalog and return its prepared value."""
        self.calls.append(("fetch_catalog", access_token))
        return CATALOG

    def pick_products(self, settings: object, items: list[RequestedItem], catalog: Catalog) -> MatchAnswer:
        """Record the call to pick_products and return its prepared value."""
        self.calls.append(("pick_products", settings, items, catalog))
        return ANSWER

    def confirm_matches(self, answer: MatchAnswer, items: list[RequestedItem], catalog: Catalog) -> MatchResult:
        """Record the call to confirm_matches and return its prepared value."""
        self.calls.append(("confirm_matches", answer, items, catalog))
        return RESULT


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> RecordedSteps:
    """Replace the four steps for one test."""
    recorded_steps = RecordedSteps()
    for step_name in ("ensure_fresh_tokens", "fetch_catalog", "pick_products", "confirm_matches"):
        monkeypatch.setattr(bling_search, step_name, getattr(recorded_steps, step_name))
    return recorded_steps


def test_each_step_gets_what_the_one_before_returned(steps: RecordedSteps) -> None:
    """Token → catalog → LLM picks → confirmation, and the confirmation is the result."""
    result = find_in_bling(SETTINGS, ITEMS)

    assert steps.calls == [
        ("ensure_fresh_tokens", SETTINGS),
        ("fetch_catalog", TOKENS.access_token),
        ("pick_products", SETTINGS, ITEMS, CATALOG),
        ("confirm_matches", ANSWER, ITEMS, CATALOG),
    ]
    assert result is RESULT


def test_no_items_means_no_bling_and_no_llm(steps: RecordedSteps) -> None:
    """Nothing to search: no request goes out and nothing is found or left over."""
    result = find_in_bling(SETTINGS, [])

    assert steps.calls == []
    assert result == MatchResult(found=[], not_found=[])
