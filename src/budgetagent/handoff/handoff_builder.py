"""Build what Dimas gets for one email: the quote, plus where the customer's email is in the store's Gmail."""

from budgetagent.handoff.handoff_schema import EmailReference, QuoteHandoff
from budgetagent.inbox.email_schema import IncomingEmail
from budgetagent.inbox.gmail_link import gmail_link
from budgetagent.sourcing.quote_schema import Quote


def build_quote_handoff(incoming_email: IncomingEmail, quote: Quote, gmail_account: str) -> QuoteHandoff:
    """Put the quote together with the reference of the email it answers, in the current contract version."""
    return QuoteHandoff(
        schema_version=1,
        kind="quote",
        email=email_reference_of(incoming_email, gmail_account),
        quote=quote,
    )


def email_reference_of(incoming_email: IncomingEmail, gmail_account: str) -> EmailReference:
    """Keep what tells the email apart, and a link that opens it in the store's Gmail account."""
    return EmailReference(
        message_id=incoming_email.message_id,
        subject=incoming_email.subject,
        sent_at=incoming_email.sent_at,
        gmail_link=gmail_link(gmail_account, incoming_email.message_id),
    )
