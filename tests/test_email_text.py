"""Tests for turning an email and its PDFs into the clean text the LLM reads."""

from budgetagent.inbox.email_parser import parse_email
from budgetagent.inbox.email_text import email_as_text
from fake_email import make_raw_email
from fake_pdf import make_text_pdf


def text_of(raw_email: bytes) -> str:
    """Run the whole inbox step: raw bytes in, LLM text out."""
    return email_as_text(parse_email(raw_email))


def test_html_table_becomes_a_markdown_table() -> None:
    """Item tables keep their rows and columns."""
    html_body = (
        "<table><tr><td>ITEM</td><td>QTD</td></tr>"
        "<tr><td>Cabo flexível 2,5mm</td><td>100</td></tr></table>"
    )

    llm_text = text_of(make_raw_email(html_body=html_body))

    assert "| ITEM | QTD |" in llm_text
    assert "| --- | --- |" in llm_text
    assert "| Cabo flexível 2,5mm | 100 |" in llm_text


def test_plain_text_body_is_used_when_there_is_no_html() -> None:
    """Without an HTML part the plain-text part is the body."""
    assert "preciso de 3 tomadas" in text_of(make_raw_email(text_body="preciso de 3 tomadas"))


def test_tracking_parameters_are_removed_and_product_parameters_kept() -> None:
    """Ad and analytics parameters go; the ones that pick the product stay."""
    product_link = "https://loja.exemplo.com/p/MLB123?pdp_filters=item_id%3AMLB9&gclid=abc&utm_source=google"

    llm_text = text_of(make_raw_email(text_body=f"modelo de referencia: {product_link}"))

    assert "pdp_filters=item_id%3AMLB9" in llm_text
    assert "gclid" not in llm_text
    assert "utm_source" not in llm_text


def test_contact_data_is_masked_but_codes_cnpj_and_cep_are_kept() -> None:
    """Phones and emails are hidden; numbers that look alike but are not contacts stay."""
    text_body = (
        "Fone: (11) 91234-5678 ou 11 3456-7890, email compras@exemplo.com.br\n"
        "CNPJ 12.345.678/0001-90, codigo 7891234567895, CEP 12345-678"
    )

    llm_text = text_of(make_raw_email(text_body=text_body))

    assert "91234-5678" not in llm_text
    assert "3456-7890" not in llm_text
    assert "compras@exemplo.com.br" not in llm_text
    assert llm_text.count("[telefone removido]") == 2
    assert "[email removido]" in llm_text
    assert "12.345.678/0001-90" in llm_text
    assert "7891234567895" in llm_text
    assert "12345-678" in llm_text


def test_pdf_text_follows_the_body_under_its_own_header() -> None:
    """The body comes first, then each PDF, numbered, without its file name."""
    pdf_content = make_text_pdf([["10 UN Cabo flexível 2,5mm", "Contato: (11) 99876-5432"]])
    raw_email = make_raw_email(
        text_body="Segue pedido em anexo.",
        attachments=[("Requisicao Fulano de Tal.pdf", pdf_content, "application/pdf")],
    )

    llm_text = text_of(raw_email)

    assert llm_text.index("Segue pedido em anexo.") < llm_text.index("[Anexo PDF 1]")
    assert "10 UN Cabo flexível 2,5mm" in llm_text
    assert "99876-5432" not in llm_text
    assert "Fulano" not in llm_text


def test_pdf_without_readable_text_becomes_a_note() -> None:
    """A broken or scanned PDF is announced instead of silently vanishing."""
    raw_email = make_raw_email(text_body="segue anexo", attachments=[("pedido.pdf", b"not a pdf", "application/pdf")])

    assert "[Anexo PDF 1: sem texto legível, pode ser imagem escaneada]" in text_of(raw_email)


def test_non_breaking_spaces_and_blank_lines_are_tidied() -> None:
    """No &nbsp; and no runs of empty lines reach the LLM."""
    llm_text = text_of(make_raw_email(html_body="<p>Bom dia</p><p></p><p></p><p></p><p>Lista:</p>"))

    assert " " not in llm_text
    assert "\n\n\n" not in llm_text
