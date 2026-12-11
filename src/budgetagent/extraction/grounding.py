"""Check that what the LLM extracted is really written in the email.

A model that was fooled, or that made something up, returns text the customer
never wrote. Every item description, reference link and the billing CNPJ must
be found in the original email (HTML, plain text and PDF text), not in the
cleaned text the model read, so damage done by our own cleaning shows up too.
"""

import html
import re
import unicodedata

from bs4 import BeautifulSoup

from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.inbox.email_schema import IncomingEmail
from budgetagent.inbox.email_text import remove_tracking_from_urls
from budgetagent.inbox.pdf_text import pdf_as_text

# With or without the usual dots, slash and hyphen: 12.345.678/0001-90 or 12345678000190.
CNPJ_PATTERN = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}")
NON_DIGIT = re.compile(r"\D")
WHITESPACE = re.compile(r"\s+")


def grounding_problems(quote_request: QuoteRequest, incoming_email: IncomingEmail) -> list[str]:
    """Return one line per extracted value missing from the original email; empty when everything is there."""
    original_text = original_text_of(incoming_email)
    problems = description_problems(quote_request.items, original_text)
    problems += link_problems(quote_request.items, original_text)
    problems += cnpj_problems(quote_request.billing_cnpj, original_text)
    return problems


def original_text_of(incoming_email: IncomingEmail) -> str:
    """Join every text the email carries: visible HTML text, raw HTML (link targets), plain text and PDF text."""
    html_body = incoming_email.html_body or ""
    original_texts = [
        BeautifulSoup(html_body, "html.parser").get_text(),
        # Link addresses only live inside tag attributes, so the raw HTML is searched too.
        html.unescape(html_body),
        incoming_email.text_body or "",
    ]
    original_texts += [pdf_as_text(pdf_attachment.content) for pdf_attachment in incoming_email.pdf_attachments]
    return "\n".join(original_texts)


def description_problems(items: list[RequestedItem], original_text: str) -> list[str]:
    """Report item descriptions that do not appear in the email."""
    squashed_original = squashed(original_text)
    return [
        f"item description not in the email: {item.description!r}"
        for item in items
        if squashed(item.description) not in squashed_original
    ]


def link_problems(items: list[RequestedItem], original_text: str) -> list[str]:
    """Report reference links that do not appear in the email, both compared without tracking parameters."""
    original_without_tracking = remove_tracking_from_urls(original_text)
    return [
        f"reference link not in the email: {item.reference_url!r}"
        for item in items
        if item.reference_url is not None and item.reference_url not in original_without_tracking
    ]


def cnpj_problems(billing_cnpj: str | None, original_text: str) -> list[str]:
    """Report a billing CNPJ whose digits match no CNPJ written in the email."""
    if billing_cnpj is None:
        return []
    cnpj_digits_in_email = {NON_DIGIT.sub("", cnpj_match) for cnpj_match in CNPJ_PATTERN.findall(original_text)}
    if NON_DIGIT.sub("", billing_cnpj) in cnpj_digits_in_email:
        return []
    return [f"billing CNPJ not in the email: {billing_cnpj!r}"]


def squashed(text: str) -> str:
    """Lower-case the text and drop accents and all whitespace, so layout and accent slips never count."""
    decomposed_text = unicodedata.normalize("NFKD", text)
    text_without_accents = "".join(character for character in decomposed_text if not unicodedata.combining(character))
    return WHITESPACE.sub("", text_without_accents.casefold())
