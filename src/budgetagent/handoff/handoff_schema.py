"""Shape of what this agent hands to Dimas for one customer email: the quote and the email it answers.

Dimas, the store's Telegram assistant, numbers the quote, prints the PDF, sends
it to the owner and changes it when asked. It keeps a copy of this file and of
sourcing/quote_schema.py: they are the contract between the two projects, and
a file that does not match it is put aside by Dimas, never guessed at.
schema_version goes up whenever the shape changes; kind leaves room for the
owner alerts of stage 7.
"""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from budgetagent.sourcing.quote_schema import Quote


class EmailReference(BaseModel):
    """The customer email a quote answers: enough to tell it apart and to open it in the store's Gmail."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: str
    subject: str
    sent_at: AwareDatetime
    gmail_link: str


class QuoteHandoff(BaseModel):
    """One quote handed to Dimas, with the email it answers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    kind: Literal["quote"]
    email: EmailReference
    quote: Quote
