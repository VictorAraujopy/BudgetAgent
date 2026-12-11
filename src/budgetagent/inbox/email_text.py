"""Turn an IncomingEmail (body plus PDF attachments) into the clean text the LLM reads.

The HTML part is preferred over the plain-text part: converted to markdown it
keeps the shape of item tables, which the plain-text part loses. Each PDF's
text follows the body under its own header. Email addresses and phone numbers
are masked everywhere, since this text leaves the store.
"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from markdownify import markdownify

from budgetagent.inbox.email_schema import IncomingEmail, PdfAttachment
from budgetagent.inbox.pdf_text import pdf_as_text

TRACKING_PARAMETERS = frozenset({
    "from", "gclid", "gclsrc", "gbraid", "wbraid", "gad_source", "gad_campaignid",
    "gads_t_sig", "srsltid", "fbclid", "msclkid",
    "campaignid", "adgroupid", "adid", "targetid",
})
TRACKING_PARAMETER_PREFIXES = ("utm_", "matt_", "cq_")
URL_PATTERN = re.compile(r"https?://[^\s<>()\[\]\"']+")
EMAIL_ADDRESS_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# The hyphen is required so product codes, quantities and CNPJs are never taken for phones.
PHONE_NUMBER_PATTERN = re.compile(r"(?:\+?55\s?)?(?:\(\d{2}\)\s?|\b\d{2}\s)?\b9?\d{4}-\d{4}\b")
EMAIL_ADDRESS_PLACEHOLDER = "[email removido]"
PHONE_NUMBER_PLACEHOLDER = "[telefone removido]"
THREE_OR_MORE_LINE_BREAKS = re.compile(r"\n{3,}")


def email_as_text(incoming_email: IncomingEmail) -> str:
    """Return the body and the text of every PDF attachment, cleaned for the LLM."""
    text_sections = [body_as_text(incoming_email)]
    for attachment_number, pdf_attachment in enumerate(incoming_email.pdf_attachments, start=1):
        text_sections.append(pdf_section(attachment_number, pdf_attachment))
    joined_text = "\n\n".join(text_sections)
    text_without_tracking = remove_tracking_from_urls(joined_text)
    text_without_contacts = mask_contact_data(text_without_tracking)
    return tidy_whitespace(text_without_contacts)


def body_as_text(incoming_email: IncomingEmail) -> str:
    """Return the body as markdown from the HTML part, or the plain-text part when there is no HTML."""
    if incoming_email.html_body is not None:
        return html_to_markdown(incoming_email.html_body)
    return incoming_email.text_body or ""


def pdf_section(attachment_number: int, pdf_attachment: PdfAttachment) -> str:
    """Return one PDF's text under a header line, or a note when it has no readable text."""
    pdf_text = pdf_as_text(pdf_attachment.content)
    # The file name is left out: it may carry a person's name and the LLM does not need it.
    if not pdf_text.strip():
        return f"[Anexo PDF {attachment_number}: sem texto legível, pode ser imagem escaneada]"
    return f"[Anexo PDF {attachment_number}]\n{pdf_text}"


def html_to_markdown(html: str) -> str:
    """Convert email HTML to markdown, keeping tables and dropping images."""
    return markdownify(
        html,
        heading_style="ATX",
        table_infer_header=True,
        strip=["img"],
        # The text goes to an LLM, not a markdown renderer: escaping would alter product codes.
        escape_asterisks=False,
        escape_underscores=False,
    )


def remove_tracking_from_urls(text: str) -> str:
    """Drop advertising and tracking parameters from every URL in the text."""
    return URL_PATTERN.sub(url_without_tracking, text)


def url_without_tracking(url_match: re.Match[str]) -> str:
    """Rebuild one matched URL keeping only the parameters that identify the product."""
    url_parts = urlsplit(url_match.group())
    query_parameters = parse_qsl(url_parts.query, keep_blank_values=True)
    kept_parameters = [(name, value) for name, value in query_parameters if not is_tracking_parameter(name)]
    return urlunsplit((url_parts.scheme, url_parts.netloc, url_parts.path, urlencode(kept_parameters), url_parts.fragment))


def is_tracking_parameter(parameter_name: str) -> bool:
    """Tell whether a URL parameter only serves ads or analytics."""
    lowered_name = parameter_name.lower()
    return lowered_name in TRACKING_PARAMETERS or lowered_name.startswith(TRACKING_PARAMETER_PREFIXES)


def mask_contact_data(text: str) -> str:
    """Hide email addresses and phone numbers: the LLM needs neither to list the items."""
    text_without_email_addresses = EMAIL_ADDRESS_PATTERN.sub(EMAIL_ADDRESS_PLACEHOLDER, text)
    return PHONE_NUMBER_PATTERN.sub(PHONE_NUMBER_PLACEHOLDER, text_without_email_addresses)


def tidy_whitespace(text: str) -> str:
    """Turn non-breaking spaces into plain ones, trim line ends and collapse runs of blank lines."""
    text_with_plain_spaces = text.replace("\xa0", " ")
    trimmed_lines = [line.rstrip() for line in text_with_plain_spaces.splitlines()]
    joined_text = "\n".join(trimmed_lines)
    return THREE_OR_MORE_LINE_BREAKS.sub("\n\n", joined_text).strip()
