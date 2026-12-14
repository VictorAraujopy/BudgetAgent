"""Tests for dropping a quote in Dimas's inbox folder, in a temporary folder."""

import stat
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from budgetagent.handoff.dimas_inbox import DimasInboxMissingError, hand_to_dimas, handoff_file_name
from budgetagent.handoff.handoff_builder import build_quote_handoff
from budgetagent.handoff.handoff_schema import QuoteHandoff
from budgetagent.inbox.email_parser import parse_email
from budgetagent.sourcing.quote_schema import Quote
from fake_email import make_raw_email


def invented_handoff(markup_percent: str = "30") -> QuoteHandoff:
    """Return the handoff of an invented email and an empty quote."""
    quote = Quote(
        issued_on=date(2026, 12, 14),
        customer_email="compras@exemplo.com.br",
        billing_cnpj=None,
        delivery_address=None,
        markup_percent=Decimal(markup_percent),
        lines=[],
        unpriced_items=[],
    )
    incoming_email = parse_email(make_raw_email(text_body="Preciso de 10 disjuntores 20A."))
    return build_quote_handoff(incoming_email, quote, "loja@exemplo.com.br")


def test_handoff_lands_whole_as_json_readable_by_this_user_only(tmp_path: Path) -> None:
    handoff = invented_handoff()

    handoff_path = hand_to_dimas(handoff, tmp_path)

    assert QuoteHandoff.model_validate_json(handoff_path.read_text()) == handoff
    assert stat.S_IMODE(handoff_path.stat().st_mode) == 0o600
    assert [path.name for path in tmp_path.iterdir()] == [handoff_path.name]


def test_same_email_handed_again_replaces_its_file(tmp_path: Path) -> None:
    hand_to_dimas(invented_handoff("30"), tmp_path)

    handoff_path = hand_to_dimas(invented_handoff("40"), tmp_path)

    assert len(list(tmp_path.iterdir())) == 1
    assert QuoteHandoff.model_validate_json(handoff_path.read_text()).quote.markup_percent == Decimal("40")


def test_missing_folder_stops_without_creating_it(tmp_path: Path) -> None:
    missing_folder = tmp_path / "DimasAgent" / "data" / "quote_inbox"

    with pytest.raises(DimasInboxMissingError, match="QUOTE_INBOX_DIR"):
        hand_to_dimas(invented_handoff(), missing_folder)
    assert not missing_folder.exists()


def test_file_name_is_stable_per_email_and_safe() -> None:
    file_name = handoff_file_name("<a/b@exemplo.com.br>")

    assert file_name == handoff_file_name("<a/b@exemplo.com.br>")
    assert file_name != handoff_file_name("<outro@exemplo.com.br>")
    assert file_name.startswith("quote-") and file_name.endswith(".json")
    assert "/" not in file_name and "<" not in file_name
