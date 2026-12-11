"""Turn the bytes of a PDF attachment into plain text.

Only PDFs with a text layer can be read: a scanned image yields no text.
Attachments are untrusted input, so a broken or locked file never stops the agent.
"""

from io import BytesIO

from pypdf import PdfReader

# Quote requests are a few pages long; a much longer PDF is a catalog or a manual.
MAX_PDF_PAGES = 20
EMPTY_PASSWORD = ""


def pdf_as_text(pdf_content: bytes) -> str:
    """Return the text of the PDF's first pages, or an empty string when it cannot be read."""
    try:
        pdf_reader = PdfReader(BytesIO(pdf_content))
        if pdf_reader.is_encrypted:
            pdf_reader.decrypt(EMPTY_PASSWORD)
        total_pages = len(pdf_reader.pages)
        page_texts = [pdf_reader.pages[page_index].extract_text() for page_index in range(min(total_pages, MAX_PDF_PAGES))]
    # pypdf raises many different error types on broken or locked files.
    except Exception:
        return ""
    pdf_text = "\n".join(page_texts)
    if total_pages > MAX_PDF_PAGES:
        return f"{pdf_text}\n[PDF cortado: lidas {MAX_PDF_PAGES} de {total_pages} páginas]"
    return pdf_text
