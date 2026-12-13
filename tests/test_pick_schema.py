"""Tests for the shape of the LLM's answer in the online picking step."""

import pytest
from pydantic import ValidationError

from budgetagent.sourcing.pick_schema import PickAnswer


def test_answer_with_exact_listings_is_valid() -> None:
    """Exact listings, no equivalents and no note."""
    answer = PickAnswer.model_validate({
        "exact_offers": [{"result_number": 3, "title": "Fita isolante 20 m preta", "units_per_listing": 1}],
        "equivalent_offers": [],
        "similar_note": None,
    })

    assert answer.exact_offers[0].result_number == 3


def test_answer_with_a_price_is_rejected() -> None:
    """The LLM never handles prices: a field the shape does not have is refused."""
    with pytest.raises(ValidationError):
        PickAnswer.model_validate({
            "exact_offers": [{"result_number": 3, "title": "Fita isolante 20 m preta", "units_per_listing": 1, "price": 6.5}],
            "equivalent_offers": [],
            "similar_note": None,
        })


def test_a_listing_holds_at_least_one_unit() -> None:
    """Zero units would make the unit price a division by zero."""
    with pytest.raises(ValidationError):
        PickAnswer.model_validate({
            "exact_offers": [{"result_number": 3, "title": "Fita isolante 20 m preta", "units_per_listing": 0}],
            "equivalent_offers": [],
            "similar_note": None,
        })
