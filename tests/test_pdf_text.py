"""Tests for reading the text out of PDF attachments."""

from budgetagent.inbox.pdf_text import MAX_PDF_PAGES, pdf_as_text
from fake_pdf import make_text_pdf


def test_reads_the_text_layer_line_by_line() -> None:
    """Each line of the PDF, accents included, comes out as text."""
    pdf_content = make_text_pdf([["10 UN Cabo flexível 2,5mm azul", "5 UN Disjuntor bipolar 25A"]])

    pdf_text = pdf_as_text(pdf_content)

    assert "10 UN Cabo flexível 2,5mm azul" in pdf_text
    assert "5 UN Disjuntor bipolar 25A" in pdf_text


def test_broken_file_returns_empty_text_instead_of_failing() -> None:
    """An attachment that is not a valid PDF never stops the agent."""
    assert pdf_as_text(b"this is not a pdf") == ""


def test_long_pdf_is_cut_with_a_note() -> None:
    """Only the first pages are read, and the text says the PDF was cut."""
    total_pages = MAX_PDF_PAGES + 2
    pdf_content = make_text_pdf([[f"pagina {page_number}"] for page_number in range(1, total_pages + 1)])

    pdf_text = pdf_as_text(pdf_content)

    assert f"pagina {MAX_PDF_PAGES}" in pdf_text
    assert f"pagina {total_pages}" not in pdf_text
    assert f"lidas {MAX_PDF_PAGES} de {total_pages} páginas" in pdf_text
