"""Tests for picking store products, with the LLM call replaced and an invented catalog."""

import re
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing import product_matcher
from budgetagent.sourcing.catalog_schema import Catalog, CatalogProduct
from budgetagent.sourcing.match_schema import AnsweredMatch, MatchAnswer
from budgetagent.sourcing.product_matcher import build_prompt, confirm_matches, pick_products

MATCHING_MODELS = ["vendor/big-model", "vendor/backup-model"]
SETTINGS = SimpleNamespace(matching_llm_models=MATCHING_MODELS)

# In alphabetical order, as fetch_catalog delivers them: line 1, line 2, line 3.
CABLE = CatalogProduct(bling_id=16001234576, name="CABO FLEX 2,5MM AZUL 100M", code="", price=Decimal("219.00"))
BREAKER = CatalogProduct(bling_id=16001234567, name="DISJ DIN 20A CURVA C", code="D20", price=Decimal("12.90"))
TAPE = CatalogProduct(bling_id=16005550001, name="FITA ISOLANTE 20M", code="F20", price=Decimal("6.50"))
CATALOG = Catalog(products=[CABLE, BREAKER, TAPE])
LINE_OF = {CABLE.bling_id: 1, BREAKER.bling_id: 2, TAPE.bling_id: 3}


def requested_item(description: str, notes: str | None = None) -> RequestedItem:
    """Return an invented item with a quantity, so the tests can check it never reaches the LLM."""
    return RequestedItem(description=description, quantity=37, unit="UN", reference_url="https://loja.exemplo.com/p/123", notes=notes)


BREAKER_ITEM = requested_item("disjuntor 20 amperes")
CABLE_ITEM = requested_item("fio 2,5 azul rolo", notes="marca Sil")
LAMP_ITEM = requested_item("lâmpada de sódio 400W")
ITEMS = [BREAKER_ITEM, CABLE_ITEM, LAMP_ITEM]


def pick(item_number: int, product: CatalogProduct | None, similar_note: str | None = None) -> AnsweredMatch:
    """Return the LLM's pick of a product for an item, by its catalog line, or its "nothing fits"."""
    if product is None:
        return AnsweredMatch(item_number=item_number, line_number=None, product_name=None, similar_note=None)
    return AnsweredMatch(item_number=item_number, line_number=LINE_OF[product.bling_id], product_name=product.name, similar_note=similar_note)


class RecordedQuestion:
    """Stands in for ask_for_json: keeps what was asked and returns a prepared answer."""

    def __init__(self, answer: MatchAnswer) -> None:
        self.answer = answer
        self.questions: list[dict] = []

    def ask_for_json(
        self, settings: object, models: list[str], instructions: str, user_text: str, answer_shape: type[BaseModel]
    ) -> MatchAnswer:
        """Record the question instead of calling the LLM."""
        self.questions.append({"models": models, "instructions": instructions, "user_text": user_text, "answer_shape": answer_shape})
        return self.answer


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> RecordedQuestion:
    """Replace the LLM call for one test."""
    recorded_question = RecordedQuestion(MatchAnswer(picks=[]))
    monkeypatch.setattr(product_matcher, "ask_for_json", recorded_question.ask_for_json)
    return recorded_question


def test_prompt_lists_the_numbered_catalog_then_the_items() -> None:
    """Catalog lines counted from 1 in the catalog's order, then numbered items with unit and notes inside the tag."""
    prompt = build_prompt(ITEMS, CATALOG, "items_0a1b2c3d")

    assert prompt == (
        "1 | CABO FLEX 2,5MM AZUL 100M\n"
        "2 | DISJ DIN 20A CURVA C\n"
        "3 | FITA ISOLANTE 20M\n"
        "\n"
        "<items_0a1b2c3d>\n"
        "1. disjuntor 20 amperes (unit: UN)\n"
        "2. fio 2,5 azul rolo (unit: UN) (notes: marca Sil)\n"
        "3. lâmpada de sódio 400W (unit: UN)\n"
        "</items_0a1b2c3d>"
    )


def test_prompt_has_no_price_no_quantity_no_bling_id_and_no_link() -> None:
    """The LLM cannot change a number it never sees, and the link stays out until a test shows it is needed."""
    prompt = build_prompt(ITEMS, CATALOG, "items_0a1b2c3d")

    for left_out in ("12.90", "12,90", "219", "6.50", "6,50", "37", "16001234567", "loja.exemplo.com"):
        assert left_out not in prompt


def test_the_matching_models_are_asked(recorded: RecordedQuestion) -> None:
    """Picking products uses its own model list, not the extraction's."""
    pick_products(SETTINGS, ITEMS, CATALOG)

    assert recorded.questions[0]["models"] == MATCHING_MODELS
    assert recorded.questions[0]["answer_shape"] is MatchAnswer


def test_items_go_inside_a_tag_the_rules_name(recorded: RecordedQuestion) -> None:
    """The rules point to the same random tag that fences the items."""
    pick_products(SETTINGS, ITEMS, CATALOG)

    question = recorded.questions[0]
    items_tag = re.search(r"<(items_[0-9a-f]{8})>\n1\. ", question["user_text"]).group(1)
    assert question["user_text"].endswith(f"</{items_tag}>")
    assert f"<{items_tag}> and </{items_tag}>" in question["instructions"]


def test_tag_code_changes_on_every_call(recorded: RecordedQuestion) -> None:
    """A customer cannot learn the code from one email and reuse it in the next."""
    pick_products(SETTINGS, ITEMS, CATALOG)
    pick_products(SETTINGS, ITEMS, CATALOG)

    first_tag, second_tag = (re.search(r"<(items_[0-9a-f]{8})>", question["user_text"]).group(1) for question in recorded.questions)
    assert first_tag != second_tag


def test_confirmed_pick_carries_the_catalog_product_and_its_price() -> None:
    """A good pick is found with the product from the catalog, so the price is Bling's; a null pick is not found."""
    answer = MatchAnswer(picks=[pick(1, BREAKER), pick(2, CABLE, similar_note="Cabo flexível no lugar de fio"), pick(3, None)])

    result = confirm_matches(answer, ITEMS, CATALOG)

    assert [(match.item, match.product, match.similar_note) for match in result.found] == [
        (BREAKER_ITEM, BREAKER, None),
        (CABLE_ITEM, CABLE, "Cabo flexível no lugar de fio"),
    ]
    assert result.found[0].product.price == Decimal("12.90")
    assert result.not_found == [LAMP_ITEM]


@pytest.mark.parametrize("line_number", [0, 4, 31])
def test_line_that_is_not_in_the_catalog_is_not_found(line_number: int) -> None:
    """A line before the first or past the last never becomes a product."""
    invented_pick = AnsweredMatch(item_number=1, line_number=line_number, product_name=BREAKER.name, similar_note=None)

    result = confirm_matches(MatchAnswer(picks=[invented_pick]), [BREAKER_ITEM], CATALOG)

    assert result.found == []
    assert result.not_found == [BREAKER_ITEM]


def test_changed_digit_landing_on_another_product_is_not_found() -> None:
    """The breaker's name with line 1, the cable's: the line exists, but the name gives the slip away."""
    slipped_pick = AnsweredMatch(item_number=1, line_number=1, product_name=BREAKER.name, similar_note=None)

    result = confirm_matches(MatchAnswer(picks=[slipped_pick]), [BREAKER_ITEM], CATALOG)

    assert result.found == []
    assert result.not_found == [BREAKER_ITEM]


def test_name_copied_with_other_case_and_spacing_still_counts() -> None:
    """Case and spacing slips are not a different product."""
    sloppy_pick = AnsweredMatch(item_number=1, line_number=2, product_name="disj din  20a curva c ", similar_note=None)

    result = confirm_matches(MatchAnswer(picks=[sloppy_pick]), [BREAKER_ITEM], CATALOG)

    assert [match.product for match in result.found] == [BREAKER]


def test_item_the_llm_skipped_or_numbered_wrong_is_not_found() -> None:
    """Every item ends up found or not found exactly once, whatever numbers the LLM used."""
    answer = MatchAnswer(picks=[pick(1, BREAKER), pick(7, CABLE)])

    result = confirm_matches(answer, ITEMS, CATALOG)

    assert [match.item for match in result.found] == [BREAKER_ITEM]
    assert result.not_found == [CABLE_ITEM, LAMP_ITEM]
