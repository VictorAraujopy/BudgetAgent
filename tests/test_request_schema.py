"""Tests for the shape the LLM answer must have."""

import pytest
from pydantic import ValidationError

from budgetagent.extraction.request_schema import QuoteRequest

CUSTOMER_REQUEST = {
    "is_customer_quote_request": True,
    "suspicious_instructions": [],
    "billing_cnpj": "12.345.678/0001-90",
    "delivery_address": None,
    "notes": None,
    "items": [
        {"description": "Cabo flexível 2,5mm azul", "quantity": 100, "unit": "MT", "reference_url": None, "notes": None},
    ],
}


def test_customer_request_with_items_is_valid() -> None:
    """A normal customer request passes."""
    quote_request = QuoteRequest.model_validate(CUSTOMER_REQUEST)

    assert quote_request.items[0].quantity == 100


def test_customer_request_without_items_is_rejected() -> None:
    """Saying it is a customer request but listing nothing is a broken answer."""
    with pytest.raises(ValidationError, match="at least one item"):
        QuoteRequest.model_validate(CUSTOMER_REQUEST | {"items": []})


def test_email_that_is_not_a_request_may_have_no_items() -> None:
    """A supplier quote or an invoice comes back with an empty item list."""
    not_a_request = CUSTOMER_REQUEST | {"is_customer_quote_request": False, "billing_cnpj": None, "items": []}

    assert QuoteRequest.model_validate(not_a_request).items == []


def test_classification_comes_first_in_the_template_sent_to_the_llm() -> None:
    """The LLM decides what the email is before listing items."""
    field_order = list(QuoteRequest.model_json_schema()["properties"])

    assert field_order[0] == "is_customer_quote_request"


def test_unknown_field_is_rejected() -> None:
    """A field the template does not have, like a price, is never accepted."""
    with pytest.raises(ValidationError, match="Extra inputs"):
        QuoteRequest.model_validate(CUSTOMER_REQUEST | {"price": 10.5})
