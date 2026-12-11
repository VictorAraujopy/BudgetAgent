"""Tests for skipping, by headers alone, emails that cannot be new quote requests."""

from email.message import EmailMessage

import pytest

from budgetagent.inbox.request_filter import reason_to_skip

STORE_ADDRESS = "loja@exemplo.com.br"


def headers_with(**extra_headers: str) -> EmailMessage:
    """Return the headers of an ordinary customer email plus the given ones (underscores become hyphens)."""
    headers = EmailMessage()
    headers["From"] = "Comprador <compras@cliente.com.br>"
    headers["Subject"] = "Orçamento de material elétrico"
    for name, value in extra_headers.items():
        header_name = name.replace("_", "-")
        del headers[header_name]
        headers[header_name] = value
    return headers


def test_ordinary_customer_email_is_kept() -> None:
    """A new email from a customer is a possible request."""
    assert reason_to_skip(headers_with(), STORE_ADDRESS) is None


def test_email_sent_by_the_store_is_skipped() -> None:
    """The store's own quotes, sent to customers, are not requests."""
    assert reason_to_skip(headers_with(From="DM <LOJA@exemplo.com.br>"), STORE_ADDRESS) == "sent by the store"


@pytest.mark.parametrize("newsletter_header", [
    {"List_Unsubscribe": "<mailto:sair@fornecedor.com.br>"},
    {"List_Id": "<ofertas.fornecedor.com.br>"},
    {"Precedence": "bulk"},
])
def test_newsletter_is_skipped(newsletter_header: dict[str, str]) -> None:
    """Supplier newsletters carry mailing-list headers."""
    assert reason_to_skip(headers_with(**newsletter_header), STORE_ADDRESS) == "newsletter"


@pytest.mark.parametrize("automated_header", [
    {"Auto_Submitted": "auto-generated"},
    {"From": "Sistema <no-reply@portal.com.br>"},
    {"From": "Portal <naoresponda@portal.com.br>"},
])
def test_automated_message_is_skipped(automated_header: dict[str, str]) -> None:
    """Messages sent by systems, not people, are skipped."""
    assert reason_to_skip(headers_with(**automated_header), STORE_ADDRESS) == "automated message"


@pytest.mark.parametrize("subject", ["RES: Orçamento", "Re: cotação", "ENC: Proposta", "Fwd: orçamento", "TR: cotação"])
def test_reply_or_forward_by_subject_is_skipped(subject: str) -> None:
    """Portuguese and English reply/forward prefixes are recognized."""
    assert reason_to_skip(headers_with(Subject=subject), STORE_ADDRESS) == "reply or forward"


def test_reply_without_prefix_is_caught_by_its_header() -> None:
    """Some clients drop the prefix but still mark what the email answers."""
    headers = headers_with(In_Reply_To="<orcamento-1@exemplo.com.br>")

    assert reason_to_skip(headers, STORE_ADDRESS) == "reply or forward"


def test_subject_that_only_starts_like_a_prefix_is_kept() -> None:
    """A word such as "Resistência" is not a reply prefix: the colon is required."""
    assert reason_to_skip(headers_with(Subject="Resistência para chuveiro - orçamento"), STORE_ADDRESS) is None
