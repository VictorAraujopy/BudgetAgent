"""Tests for the shape the LLM's product picks must have."""

import pytest
from pydantic import ValidationError

from budgetagent.sourcing.match_schema import MatchAnswer

PICKS = {
    "picks": [
        {"item_number": 1, "line_number": 412, "product_name": "DISJUNTOR DIN 20A CURVA C", "similar_note": None},
        {"item_number": 2, "line_number": None, "product_name": None, "similar_note": None},
    ],
}


def test_answer_with_a_pick_and_a_null_is_valid() -> None:
    """A product for one item and "nothing fits" for another is a normal answer."""
    answer = MatchAnswer.model_validate(PICKS)

    assert answer.picks[0].line_number == 412
    assert answer.picks[1].line_number is None


def test_a_price_in_the_answer_is_rejected() -> None:
    """The LLM has no field for a price, so it can never hand one to the quote."""
    pick_with_price = PICKS["picks"][0] | {"price": 9.9}

    with pytest.raises(ValidationError, match="Extra inputs"):
        MatchAnswer.model_validate({"picks": [pick_with_price]})
