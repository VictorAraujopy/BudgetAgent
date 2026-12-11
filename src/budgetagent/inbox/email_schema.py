"""Shape of an email the inbox step hands to the rest of the pipeline.

Every email source (.eml file now, Gmail IMAP later) returns this same shape,
so the next steps never need to know where the email came from.
"""

from pydantic import AwareDatetime, BaseModel, ConfigDict


class PdfAttachment(BaseModel):
    """One PDF file attached to the email, still in its raw bytes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    filename: str
    content: bytes


class IncomingEmail(BaseModel):
    """One email already unpacked from its raw format: envelope, free-form body and PDFs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: str
    sender_address: str
    subject: str
    sent_at: AwareDatetime
    html_body: str | None
    text_body: str | None
    pdf_attachments: list[PdfAttachment]
