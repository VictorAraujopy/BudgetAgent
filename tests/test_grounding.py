"""Tests for checking extracted values against the original email."""

from budgetagent.extraction.grounding import grounding_problems
from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.inbox.email_parser import parse_email
from fake_email import make_raw_email
from fake_pdf import make_text_pdf

PRODUCT_LINK = "https://loja.exemplo.com/p/MLB123?pdp_filters=item_id%3AMLB9"


def extracted(*items: RequestedItem, billing_cnpj: str | None = None) -> QuoteRequest:
    """Return what the LLM would answer for a customer request with these items."""
    return QuoteRequest(
        is_customer_quote_request=True,
        suspicious_instructions=[],
        billing_cnpj=billing_cnpj,
        delivery_address=None,
        notes=None,
        items=list(items),
    )


def item(description: str, reference_url: str | None = None) -> RequestedItem:
    """Return one requested item with the given description and link."""
    return RequestedItem(description=description, quantity=1, unit="UN", reference_url=reference_url, notes=None)


def test_description_split_by_html_tags_and_line_breaks_is_found() -> None:
    """Outlook splits words across tags; layout, case and accents never count."""
    html_body = "<p>Cabo flex<span>ível</span>\n  2,5mm <b>AZUL</b></p>"
    incoming_email = parse_email(make_raw_email(html_body=html_body))

    assert grounding_problems(extracted(item("cabo flexivel 2,5mm azul")), incoming_email) == []


def test_invented_description_is_reported() -> None:
    """A product the customer never wrote is caught."""
    incoming_email = parse_email(make_raw_email(text_body="preciso de 10 tomadas 20A"))

    problems = grounding_problems(extracted(item("Notebook Dell Inspiron 15")), incoming_email)

    assert problems == ["item description not in the email: 'Notebook Dell Inspiron 15'"]


def test_link_is_compared_without_tracking() -> None:
    """The original link has tracking in an HTML attribute; the extracted one, without it, still matches."""
    html_body = f'<a href="{PRODUCT_LINK}&amp;gclid=abc&amp;utm_source=google">modelo</a> Disjuntor 25A'
    incoming_email = parse_email(make_raw_email(html_body=html_body))

    assert grounding_problems(extracted(item("Disjuntor 25A", PRODUCT_LINK)), incoming_email) == []


def test_invented_link_is_reported() -> None:
    """A link that is not in the email, such as a payment page, is caught."""
    incoming_email = parse_email(make_raw_email(text_body=f"Disjuntor 25A {PRODUCT_LINK}"))

    problems = grounding_problems(extracted(item("Disjuntor 25A", "https://golpe.example.com/pagar")), incoming_email)

    assert problems == ["reference link not in the email: 'https://golpe.example.com/pagar'"]


def test_cnpj_matches_with_or_without_punctuation() -> None:
    """The model may drop the dots and slash; the digits are what count."""
    incoming_email = parse_email(make_raw_email(text_body="Faturar para CNPJ 12.345.678/0001-90. Item: Disjuntor 25A"))

    assert grounding_problems(extracted(item("Disjuntor 25A"), billing_cnpj="12345678000190"), incoming_email) == []


def test_invented_cnpj_is_reported() -> None:
    """A CNPJ that is not in the email is caught, even if another one is."""
    incoming_email = parse_email(make_raw_email(text_body="CNPJ 12.345.678/0001-90. Item: Disjuntor 25A"))

    problems = grounding_problems(extracted(item("Disjuntor 25A"), billing_cnpj="99.999.999/0001-99"), incoming_email)

    assert problems == ["billing CNPJ not in the email: '99.999.999/0001-99'"]


def test_item_written_only_in_the_pdf_is_found() -> None:
    """Items listed in an attached PDF are grounded in the PDF's text."""
    pdf_content = make_text_pdf([["10 UN Luminária LED 40W"]])
    raw_email = make_raw_email(text_body="segue anexo", attachments=[("pedido.pdf", pdf_content, "application/pdf")])

    assert grounding_problems(extracted(item("Luminária LED 40W")), parse_email(raw_email)) == []
