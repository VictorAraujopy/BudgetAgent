"""Build raw emails with invented data, in the same format a .eml file or IMAP delivers."""

from email.message import EmailMessage

DEFAULT_DATE = "Thu, 11 Dec 2026 09:14:00 -0300"


def make_raw_email(
    html_body: str | None = None,
    text_body: str | None = None,
    attachments: list[tuple[str, bytes, str]] | None = None,
    date: str | None = DEFAULT_DATE,
) -> bytes:
    """Return the raw bytes of an invented email; attachments are (file name, content, content type)."""
    message = EmailMessage()
    message["Message-ID"] = "<pedido-123@exemplo.com.br>"
    message["From"] = "Comprador Teste <compras@exemplo.com.br>"
    message["Subject"] = "Orçamento de material elétrico"
    if date is not None:
        message["Date"] = date
    if text_body is not None:
        message.set_content(text_body)
    if html_body is not None and text_body is None:
        message.set_content(html_body, subtype="html")
    elif html_body is not None:
        message.add_alternative(html_body, subtype="html")
    for filename, content, content_type in attachments or []:
        main_type, sub_type = content_type.split("/")
        message.add_attachment(content, maintype=main_type, subtype=sub_type, filename=filename)
    return message.as_bytes()
