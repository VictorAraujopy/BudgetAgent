"""Tests for the parts of the Gmail collector that do not need a network connection."""

from datetime import date
from email.message import EmailMessage

import pytest

from budgetagent.inbox.gmail_imap import AgentLabel, imap_date, is_unhandled, parse_header_response

STORE_ADDRESS = "loja@exemplo.com.br"


def customer_headers() -> EmailMessage:
    """Return the headers of an ordinary customer request."""
    headers = EmailMessage()
    headers["From"] = "compras@cliente.com.br"
    headers["Subject"] = "Orçamento"
    return headers


def test_imap_date_uses_english_months_with_two_digit_day() -> None:
    """IMAP only understands dates like 01-Dec-2026."""
    assert imap_date(date(2026, 12, 1)) == "01-Dec-2026"
    assert imap_date(date(2027, 2, 15)) == "15-Feb-2027"


def test_parse_header_response_splits_uid_labels_and_headers() -> None:
    """A FETCH answer line carries the UID and the Gmail labels; the bytes carry the headers."""
    response_part = (
        b'7 (X-GM-LABELS (\\Inbox "BudgetAgent/processado") UID 4521 BODY[HEADER] {64}',
        b"From: compras@cliente.com.br\r\nSubject: =?UTF-8?Q?Or=C3=A7amento?=\r\n\r\n",
    )

    uid, labels, headers = parse_header_response(response_part)

    assert uid == b"4521"
    assert "BudgetAgent/processado" in labels
    assert str(headers["Subject"]) == "Orçamento"


@pytest.mark.parametrize("agent_label", list(AgentLabel))
def test_email_with_any_agent_label_was_already_handled(agent_label: AgentLabel) -> None:
    """Each of the agent's labels makes the collector leave the email alone."""
    gmail_labels = f'\\Inbox "{agent_label}"'

    assert not is_unhandled(b"1", gmail_labels, customer_headers(), STORE_ADDRESS)


def test_email_in_sent_folder_is_not_a_request() -> None:
    """Gmail's Sent label marks the store's own emails even from another address."""
    assert not is_unhandled(b"1", "\\Sent", customer_headers(), STORE_ADDRESS)


def test_unlabeled_customer_email_is_unhandled() -> None:
    """A customer email with no agent label still needs the agent."""
    assert is_unhandled(b"1", "\\Inbox \\Important", customer_headers(), STORE_ADDRESS)
