"""Tests for turning raw email bytes into an IncomingEmail."""

from datetime import timedelta

import pytest

from budgetagent.inbox.email_parser import parse_email
from fake_email import make_raw_email
from fake_pdf import make_text_pdf


def test_unpacks_envelope_and_keeps_only_the_sender_address() -> None:
    """Decode the subject and drop the sender's display name."""
    incoming_email = parse_email(make_raw_email(text_body="preciso de 10 cabos"))

    assert incoming_email.subject == "Orçamento de material elétrico"
    assert incoming_email.sender_address == "compras@exemplo.com.br"
    assert incoming_email.message_id == "<pedido-123@exemplo.com.br>"
    assert "preciso de 10 cabos" in incoming_email.text_body


def test_date_without_timezone_is_read_as_brasilia_time() -> None:
    """Some senders omit the timezone; their clock is Brasília time."""
    incoming_email = parse_email(make_raw_email(text_body="x", date="Thu, 11 Dec 2026 09:14:00"))

    assert incoming_email.sent_at.hour == 9
    assert incoming_email.sent_at.utcoffset() == timedelta(hours=-3)


def test_missing_date_header_fails_with_its_name() -> None:
    """A required header that is missing stops the parse with a clear message."""
    with pytest.raises(ValueError, match="Date"):
        parse_email(make_raw_email(text_body="x", date=None))


def test_collects_pdfs_including_the_ones_sent_as_generic_binary() -> None:
    """Keep every PDF, even when the mail client labels it as octet-stream, and skip images."""
    pdf_content = make_text_pdf([["10 UN Cabo flexível 2,5mm"]])
    raw_email = make_raw_email(
        text_body="segue pedido em anexo",
        attachments=[
            ("pedido.pdf", pdf_content, "application/pdf"),
            ("lista.pdf", pdf_content, "application/octet-stream"),
            ("foto.png", b"\x89PNG fake", "image/png"),
        ],
    )

    incoming_email = parse_email(raw_email)

    assert [pdf.filename for pdf in incoming_email.pdf_attachments] == ["pedido.pdf", "lista.pdf"]
    assert incoming_email.pdf_attachments[0].content == pdf_content


def test_email_without_attachments_has_no_pdfs() -> None:
    """An email with only a body yields an empty PDF list, not None."""
    incoming_email = parse_email(make_raw_email(html_body="<p>preciso de 2 disjuntores</p>"))

    assert incoming_email.pdf_attachments == []
