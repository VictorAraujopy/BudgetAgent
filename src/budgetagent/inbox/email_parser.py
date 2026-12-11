"""Turn the raw bytes of an email into an IncomingEmail.

A .eml file and an email fetched over IMAP hold the same raw format, so every
email source goes through this one parser.
"""

from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime

from budgetagent.inbox.email_schema import IncomingEmail, PdfAttachment

# Brazil has had no daylight saving time since 2019, so the offset is fixed.
BRASILIA_TIMEZONE = timezone(timedelta(hours=-3))
UNNAMED_PDF_FILENAME = "anexo.pdf"


def parse_email(raw_email: bytes) -> IncomingEmail:
    """Unpack raw email bytes into an IncomingEmail."""
    message = BytesParser(policy=policy.default).parsebytes(raw_email)
    return IncomingEmail(
        message_id=required_header(message, "Message-ID"),
        sender_address=sender_address_of(message),
        subject=str(message.get("Subject", "")),
        sent_at=sent_at_of(message),
        html_body=body_of(message, "html"),
        text_body=body_of(message, "plain"),
        pdf_attachments=pdf_attachments_of(message),
    )


def required_header(message: EmailMessage, header_name: str) -> str:
    """Return a header as plain text, failing loudly when the email lacks it."""
    header_value = message[header_name]
    if header_value is None:
        raise ValueError(f"email has no {header_name} header")
    return str(header_value)


def sent_at_of(message: EmailMessage) -> datetime:
    """Return when the email was sent, reading a Date without timezone as Brasília time."""
    sent_at = parsedate_to_datetime(required_header(message, "Date"))
    if sent_at.tzinfo is None:
        return sent_at.replace(tzinfo=BRASILIA_TIMEZONE)
    return sent_at


def sender_address_of(message: EmailMessage) -> str:
    """Return only the sender's email address, dropping the display name."""
    sender_name, sender_address = parseaddr(required_header(message, "From"))
    return sender_address


def body_of(message: EmailMessage, subtype: str) -> str | None:
    """Return the decoded body part of one subtype ("html" or "plain"), or None if absent."""
    body_part = message.get_body(preferencelist=(subtype,))
    if body_part is None:
        return None
    return body_part.get_content()


def pdf_attachments_of(message: EmailMessage) -> list[PdfAttachment]:
    """Return every PDF found in the email, in the order they appear."""
    return [
        PdfAttachment(filename=part.get_filename() or UNNAMED_PDF_FILENAME, content=part.get_content())
        for part in message.walk()
        if is_pdf_part(part)
    ]


def is_pdf_part(part: EmailMessage) -> bool:
    """Tell whether an email part is a PDF file, including PDFs sent as generic binary."""
    content_type = part.get_content_type()
    filename = (part.get_filename() or "").lower()
    # Some mail clients label PDFs as generic binary; the file name still tells.
    return content_type == "application/pdf" or (content_type == "application/octet-stream" and filename.endswith(".pdf"))
