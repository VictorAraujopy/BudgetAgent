"""Tests for picking online listings, with the LLM call replaced and invented listings."""

import re
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.sourcing import offer_picker
from budgetagent.sourcing.offer_picker import build_prompt, choose_offer, pick_offers
from budgetagent.sourcing.offer_schema import OnlineOffer
from budgetagent.sourcing.pick_schema import OfferPick, OnlinePick, PickAnswer

MATCHING_MODELS = ["vendor/big-model", "vendor/backup-model"]
SETTINGS = SimpleNamespace(matching_llm_models=MATCHING_MODELS)
ITEM = RequestedItem(description="fita isolante 20m preta", quantity=37, unit="UN", reference_url="https://loja.exemplo.com/p/123", notes="anti-chama")


def listing(title: str, price: str, store: str = "Loja Exemplo") -> OnlineOffer:
    """Return an invented listing."""
    return OnlineOffer(title=title, store=store, price=Decimal(price), link=f"https://www.google.com.br/search?ibp=oshop&q={title}")


# In the search's order: number 1, 2, 3, 4.
BRAND_TAPE = listing("Fita Isolante 20m Preta Marca A", "12.90", store="Casa do Eletricista")
TAPE_KIT = listing("Kit 10 Fitas Isolantes 20m", "59.00")
CHEAP_TAPE = listing("Fita Isolante 20m Preta Marca B", "9.50")
SHORT_TAPE = listing("Fita Isolante 10m Preta", "4.00")
OFFERS = [BRAND_TAPE, TAPE_KIT, CHEAP_TAPE, SHORT_TAPE]


def item_wanting(quantity: float | None) -> RequestedItem:
    """Return the test item asking for another quantity."""
    return ITEM.model_copy(update={"quantity": quantity})


def picked(number: int, title: str | None = None, units: int = 1) -> OfferPick:
    """Return the LLM's pick of the listing with this number, copying its title unless another one is given."""
    return OfferPick(result_number=number, title=title if title is not None else OFFERS[number - 1].title, units_per_listing=units)


def answer(exact: list[OfferPick], equivalent: list[OfferPick] | None = None, similar_note: str | None = None) -> PickAnswer:
    """Return an LLM answer with these exact and equivalent picks."""
    return PickAnswer(exact_offers=exact, equivalent_offers=equivalent or [], similar_note=similar_note)


class RecordedQuestion:
    """Stands in for ask_for_json: keeps what was asked and returns an empty answer."""

    def __init__(self) -> None:
        self.questions: list[dict] = []

    def ask_for_json(
        self, settings: object, models: list[str], instructions: str, user_text: str, answer_shape: type[BaseModel]
    ) -> PickAnswer:
        """Record the question instead of calling the LLM."""
        self.questions.append({"models": models, "instructions": instructions, "user_text": user_text, "answer_shape": answer_shape})
        return answer(exact=[])


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> RecordedQuestion:
    """Replace the LLM call for one test."""
    recorded_question = RecordedQuestion()
    monkeypatch.setattr(offer_picker, "ask_for_json", recorded_question.ask_for_json)
    return recorded_question


def test_prompt_has_the_item_then_the_numbered_titles_inside_the_tag() -> None:
    """Item with unit and notes, then titles counted from 1 in the search's order, all fenced off."""
    prompt = build_prompt(ITEM, OFFERS, "search_0a1b2c3d")

    assert prompt == (
        "<search_0a1b2c3d>\n"
        "Requested item: fita isolante 20m preta (unit: UN) (notes: anti-chama)\n"
        "\n"
        "Listings:\n"
        "1 | Fita Isolante 20m Preta Marca A\n"
        "2 | Kit 10 Fitas Isolantes 20m\n"
        "3 | Fita Isolante 20m Preta Marca B\n"
        "4 | Fita Isolante 10m Preta\n"
        "</search_0a1b2c3d>"
    )


def test_prompt_has_no_price_store_quantity_or_link() -> None:
    """The LLM judges titles only: prices, stores, the quantity and links stay with the code."""
    prompt = build_prompt(ITEM, OFFERS, "search_0a1b2c3d")

    assert "R$" not in prompt and "12.90" not in prompt and "59" not in prompt
    assert "Casa do Eletricista" not in prompt
    assert "37" not in prompt
    assert "http" not in prompt


def test_question_goes_to_the_matching_models_with_a_new_tag_each_time(recorded: RecordedQuestion) -> None:
    """The rules name the same random tag that fences the prompt, and the tag changes on every call."""
    pick_offers(SETTINGS, ITEM, OFFERS)
    pick_offers(SETTINGS, ITEM, OFFERS)

    first, second = recorded.questions
    assert first["models"] == MATCHING_MODELS
    assert first["answer_shape"] is PickAnswer
    [tag] = set(re.findall(r"<(search_[0-9a-f]{8})>", first["user_text"]))
    assert f"<{tag}>" in first["instructions"] and f"</{tag}>" in first["user_text"]
    assert re.findall(r"<(search_[0-9a-f]{8})>", second["user_text"]) != [tag]


def test_cheapest_exact_listing_is_chosen() -> None:
    """Two exact listings: the cheaper one wins, with no note."""
    pick = choose_offer(answer(exact=[picked(1), picked(3)]), ITEM, OFFERS)

    assert pick == OnlinePick(
        item=ITEM, offer=CHEAP_TAPE, units_per_listing=1, listings_to_buy=37, unit_price=Decimal("9.50"), similar_note=None,
    )


def test_exact_listing_wins_over_a_cheaper_equivalent() -> None:
    """Equivalents only count when no exact listing is confirmed, even if they cost less."""
    pick = choose_offer(answer(exact=[picked(1)], equivalent=[picked(4)], similar_note="10 m no lugar de 20 m"), ITEM, OFFERS)

    assert pick.offer == BRAND_TAPE
    assert pick.similar_note is None


def test_without_exact_listings_the_cheapest_equivalent_comes_with_its_note() -> None:
    """No exact listing: the cheapest equivalent is chosen and marked as similar."""
    pick = choose_offer(answer(exact=[], equivalent=[picked(1), picked(3)], similar_note="Marca B no lugar de marca C"), ITEM, OFFERS)

    assert pick.offer == CHEAP_TAPE
    assert pick.similar_note == "Marca B no lugar de marca C"


@pytest.mark.parametrize("wrong_pick", [
    OfferPick(result_number=0, title="Fita Isolante 20m Preta Marca A", units_per_listing=1),
    OfferPick(result_number=5, title="Fita Isolante 20m Preta Marca A", units_per_listing=1),
    OfferPick(result_number=31, title="Fita Isolante 20m Preta Marca A", units_per_listing=1),
    # A changed digit: number 1 with the title of number 3.
    OfferPick(result_number=1, title="Fita Isolante 20m Preta Marca B", units_per_listing=1),
    # A kit count the title does not have: the kit says 10.
    OfferPick(result_number=2, title="Kit 10 Fitas Isolantes 20m", units_per_listing=12),
])
def test_picks_the_list_does_not_confirm_are_refused(wrong_pick: OfferPick) -> None:
    """A number outside the list, a title that is not the one under that number, or a count not in the title, confirms nothing."""
    assert choose_offer(answer(exact=[wrong_pick]), ITEM, OFFERS) is None


def test_refused_pick_does_not_hide_a_confirmed_one() -> None:
    """The confirmed listings still count when another pick is refused."""
    pick = choose_offer(answer(exact=[picked(3, title="something else"), picked(1)]), ITEM, OFFERS)

    assert pick.offer == BRAND_TAPE


def test_title_with_other_case_and_spacing_is_accepted() -> None:
    """Case and spacing are the only slips a faithful copy may have."""
    pick = choose_offer(answer(exact=[picked(3, title="  fita isolante 20M  preta marca b")]), ITEM, OFFERS)

    assert pick.offer == CHEAP_TAPE


def test_empty_answer_finds_nothing() -> None:
    """No exact and no equivalent listing: the item is left for the owner."""
    assert choose_offer(answer(exact=[]), ITEM, OFFERS) is None


def approve_all(prices: list[str]) -> OnlinePick | None:
    """Approve one single-piece listing per price, as exact, and return the choice."""
    offers = [listing(f"Tinta 3,6L cinza {number}", price) for number, price in enumerate(prices, start=1)]
    exact_picks = [OfferPick(result_number=number, title=offer.title, units_per_listing=1) for number, offer in enumerate(offers, start=1)]
    return choose_offer(answer(exact=exact_picks), ITEM, offers)


def test_price_under_half_the_typical_one_is_left_out() -> None:
    """40 is under half the median of 100: the cheapest believable price, 100, is chosen."""
    pick = approve_all(["100.00", "110.00", "40.00"])

    assert pick.unit_price == Decimal("100.00")


@pytest.mark.parametrize(("prices", "chosen_price"), [
    # Two listings give no typical price: the cheapest is kept.
    (["100.00", "40.00"], Decimal("40.00")),
    # 60 is not under half of 100.
    (["100.00", "110.00", "60.00"], Decimal("60.00")),
])
def test_cheapest_stays_with_too_few_listings_or_a_believable_price(prices: list[str], chosen_price: Decimal) -> None:
    """Nothing is left out when there is no typical price, or when the cheapest is close to it."""
    assert approve_all(prices).unit_price == chosen_price


def test_kit_is_compared_by_the_whole_kits_the_quantity_needs() -> None:
    """30 tapes are 3 kits of 10 for 177.00, 5.90 each: cheaper than 30 single tapes for 9.50."""
    pick = choose_offer(answer(exact=[picked(3), picked(2, units=10)]), item_wanting(30), OFFERS)

    assert pick.offer == TAPE_KIT
    assert pick.units_per_listing == 10
    assert pick.listings_to_buy == 3
    assert pick.unit_price == Decimal("5.90")


def test_a_kit_is_bought_whole_when_the_quantity_needs_part_of_it() -> None:
    """37 tapes need 4 kits of 10 (236.00): the quote's total covers the 3 tapes left over."""
    pick = choose_offer(answer(exact=[picked(2, units=10)]), ITEM, OFFERS)

    assert pick.listings_to_buy == 4
    assert round(pick.unit_price * 37, 2) == Decimal("236.00")


def test_single_pieces_win_when_a_kit_would_leave_too_many_over() -> None:
    """3 tapes: 3 singles cost 28.50, a kit of 10 costs 59.00, even though each of its tapes is cheaper."""
    pick = choose_offer(answer(exact=[picked(3), picked(2, units=10)]), item_wanting(3), OFFERS)

    assert pick.offer == CHEAP_TAPE
    assert pick.listings_to_buy == 3


def test_without_a_quantity_the_price_is_for_one_unit() -> None:
    """No quantity in the email: one single tape (9.50) beats a whole kit (59.00)."""
    pick = choose_offer(answer(exact=[picked(3), picked(2, units=10)]), item_wanting(None), OFFERS)

    assert pick.offer == CHEAP_TAPE
    assert pick.listings_to_buy == 1
    assert pick.unit_price == Decimal("9.50")


def test_a_count_that_makes_each_piece_unbelievable_is_left_out_whatever_the_quantity() -> None:
    """A "kit of 50" for 8.00 is 0.16 a tape: left out even for 1 tape, where buying it would cost less than a single one."""
    fake_kit = listing("Kit 50 Fitas Isolantes 20m Preta", "8.00")
    offers = [BRAND_TAPE, CHEAP_TAPE, fake_kit]
    exact_picks = [
        OfferPick(result_number=1, title=BRAND_TAPE.title, units_per_listing=1),
        OfferPick(result_number=2, title=CHEAP_TAPE.title, units_per_listing=1),
        OfferPick(result_number=3, title=fake_kit.title, units_per_listing=50),
    ]

    pick = choose_offer(answer(exact=exact_picks), item_wanting(1), offers)

    assert pick.offer == CHEAP_TAPE


def test_count_hidden_inside_a_longer_number_is_refused() -> None:
    """10 is not written in "100 m": only a whole number counts."""
    offers = [listing("Cabo flex 2,5 mm rolo 100 m", "250.00")]

    pick = choose_offer(answer(exact=[OfferPick(result_number=1, title=offers[0].title, units_per_listing=10)]), ITEM, offers)

    assert pick is None
