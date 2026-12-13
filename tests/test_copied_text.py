"""Tests for checking a text the LLM copied back."""

from budgetagent.sourcing.copied_text import is_faithful_copy


def test_case_and_spacing_slips_still_count_as_a_faithful_copy() -> None:
    """Upper or lower case and extra spaces are the only slips accepted."""
    assert is_faithful_copy("DISJ DIN 20A  CURVA C", " disj din 20a curva c ")


def test_another_text_is_not_a_faithful_copy() -> None:
    """One character more or less is another text."""
    assert not is_faithful_copy("DISJ DIN 20A CURVA C", "DISJ DIN 25A CURVA C")


def test_nothing_copied_is_not_a_faithful_copy() -> None:
    """A missing copy never matches."""
    assert not is_faithful_copy("DISJ DIN 20A CURVA C", None)
