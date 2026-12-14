"""Tests for building what Dimas gets for one email, with an invented email and quote."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from budgetagent.handoff.handoff_builder import build_quote_handoff
from budgetagent.handoff.handoff_schema import QuoteHandoff
from budgetagent.inbox.email_parser import parse_email
from budgetagent.sourcing.quote_schema import Quote
from fake_email import make_raw_email

QUOTE = Quote(
    issued_on=date(2026, 12, 14),
    customer_email="compras@exemplo.com.br",
    billing_cnpj=None,
    delivery_address=None,
    markup_percent=Decimal("30"),
    lines=[],
    unpriced_items=[],
)


def test_handoff_carries_the_quote_and_the_email_reference() -> None:
    incoming_email = parse_email(make_raw_email(text_body="Preciso de 10 disjuntores 20A."))

    handoff = build_quote_handoff(incoming_email, QUOTE, "loja@exemplo.com.br")

    assert handoff.schema_version == 1
    assert handoff.kind == "quote"
    assert handoff.quote == QUOTE
    assert handoff.email.message_id == "<pedido-123@exemplo.com.br>"
    assert handoff.email.subject == "Orçamento de material elétrico"
    assert handoff.email.sent_at == incoming_email.sent_at
    assert "rfc822msgid%3Apedido-123%40exemplo.com.br" in handoff.email.gmail_link


def test_handoff_survives_the_trip_through_json() -> None:
    incoming_email = parse_email(make_raw_email(text_body="Preciso de 10 disjuntores 20A."))
    handoff = build_quote_handoff(incoming_email, QUOTE, "loja@exemplo.com.br")

    assert QuoteHandoff.model_validate_json(handoff.model_dump_json()) == handoff


def test_handoff_of_another_version_is_refused() -> None:
    incoming_email = parse_email(make_raw_email(text_body="Preciso de 10 disjuntores 20A."))
    handoff_json = build_quote_handoff(incoming_email, QUOTE, "loja@exemplo.com.br").model_dump(mode="json")
    handoff_json["schema_version"] = 2

    with pytest.raises(ValidationError, match="schema_version"):
        QuoteHandoff.model_validate(handoff_json)
