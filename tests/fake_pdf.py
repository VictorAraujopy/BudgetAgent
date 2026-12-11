"""Build small, valid PDF files with a text layer, so tests need no real customer file."""

PDF_HEADER = b"%PDF-1.4\n"
CATALOG_OBJECT = 1
PAGE_TREE_OBJECT = 2
FONT_OBJECT = 3
FIRST_FREE_OBJECT = 4


def make_text_pdf(pages: list[list[str]]) -> bytes:
    """Return a PDF with one page per list of text lines."""
    pdf_objects: dict[int, bytes] = {
        CATALOG_OBJECT: b"<< /Type /Catalog /Pages 2 0 R >>",
        FONT_OBJECT: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    }
    page_object_numbers = []
    for page_index, page_lines in enumerate(pages):
        page_object_number = FIRST_FREE_OBJECT + 2 * page_index
        content_object_number = page_object_number + 1
        content_stream = text_content_stream(page_lines)
        pdf_objects[content_object_number] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content_stream), content_stream)
        pdf_objects[page_object_number] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> >> >>" % content_object_number
        )
        page_object_numbers.append(page_object_number)
    page_references = b" ".join(b"%d 0 R" % number for number in page_object_numbers)
    pdf_objects[PAGE_TREE_OBJECT] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (page_references, len(pages))
    return assemble_pdf(pdf_objects)


def text_content_stream(lines: list[str]) -> bytes:
    """Return the drawing commands that write each line below the previous one."""
    escaped_lines = [line.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") for line in lines]
    show_commands = b" T* ".join(b"(%s) Tj" % escaped_line for escaped_line in escaped_lines)
    return b"BT /F1 11 Tf 14 TL 50 800 Td %s ET" % show_commands


def assemble_pdf(pdf_objects: dict[int, bytes]) -> bytes:
    """Write the numbered objects, then the table of their byte offsets that PDF readers need."""
    pdf_bytes = bytearray(PDF_HEADER)
    object_offsets = {}
    for object_number in sorted(pdf_objects):
        object_offsets[object_number] = len(pdf_bytes)
        pdf_bytes += b"%d 0 obj\n%s\nendobj\n" % (object_number, pdf_objects[object_number])
    cross_reference_start = len(pdf_bytes)
    object_count = max(pdf_objects) + 1
    pdf_bytes += b"xref\n0 %d\n0000000000 65535 f \n" % object_count
    for object_number in range(1, object_count):
        pdf_bytes += b"%010d 00000 n \n" % object_offsets[object_number]
    pdf_bytes += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (object_count, cross_reference_start)
    return bytes(pdf_bytes)
