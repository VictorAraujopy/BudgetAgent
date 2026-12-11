"""Collect new quote request emails from the store's Gmail over IMAP and label the handled ones.

Collecting is read-only: the mailbox is opened with EXAMINE and emails are
downloaded with BODY.PEEK, so nothing is moved or marked as read. The only
change the agent ever makes is adding one of its own labels. Everything runs on
"All Mail", so a request someone already archived is still found.
"""

import imaplib
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from email import policy
from enum import StrEnum
from email.message import EmailMessage
from email.parser import BytesHeaderParser

from budgetagent.inbox.email_parser import parse_email
from budgetagent.inbox.email_schema import IncomingEmail
from budgetagent.inbox.request_filter import reason_to_skip
from budgetagent.settings import Settings

LOGGER = logging.getLogger(__name__)

GMAIL_IMAP_HOST = "imap.gmail.com"
GMAIL_IMAP_PORT = 993
IMAP_TIMEOUT_SECONDS = 60
# Gmail search matches whole words: accents and plurals need their own entry.
SUBJECT_KEYWORDS = (
    "orçamento", "orcamento", "orçamentos", "orcamentos",
    "cotação", "cotacao", "cotações", "cotacoes",
    "proposta", "propostas",
)
AGENT_LABEL_PREFIX = "BudgetAgent/"
SENT_LABEL = "\\Sent"
FETCH_BATCH_SIZE = 200
# IMAP dates need English month names, whatever language the machine runs in.
IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
UID_IN_RESPONSE = re.compile(rb"UID (\d+)")
LABELS_IN_RESPONSE = re.compile(rb"X-GM-LABELS \(([^)]*)\)")
LABEL_ALREADY_EXISTS = b"[ALREADYEXISTS]"


class AgentLabel(StrEnum):
    """The labels that record what the agent did with an email; the slash groups them in Gmail."""

    PROCESSED = AGENT_LABEL_PREFIX + "processado"
    IGNORED = AGENT_LABEL_PREFIX + "ignorado"
    FAILED = AGENT_LABEL_PREFIX + "falhou"


def fetch_new_requests(settings: Settings) -> list[IncomingEmail]:
    """Return every email since the start date that may be a quote request and has no agent label yet."""
    with gmail_connection(settings) as imap:
        imap.select(all_mail_folder(imap), readonly=True)
        candidate_uids = search_quote_subjects(imap, settings.process_emails_since)
        unhandled_uids = [
            uid for uid, labels, headers in fetch_headers(imap, candidate_uids)
            if is_unhandled(uid, labels, headers, settings.gmail_user)
        ]
        new_requests = []
        for uid in unhandled_uids:
            incoming_email = download_email(imap, uid)
            if incoming_email is not None:
                new_requests.append(incoming_email)
        return new_requests


@contextmanager
def gmail_connection(settings: Settings) -> Iterator[imaplib.IMAP4_SSL]:
    """Open an IMAP session logged into the store's Gmail, always logging out at the end."""
    imap = imaplib.IMAP4_SSL(GMAIL_IMAP_HOST, GMAIL_IMAP_PORT, timeout=IMAP_TIMEOUT_SECONDS)
    # Google shows app passwords in groups of four letters; the spaces are not part of it.
    app_password = settings.gmail_app_password.get_secret_value().replace(" ", "")
    try:
        imap.login(settings.gmail_user, app_password)
        yield imap
    finally:
        imap.logout()


def all_mail_folder(imap: imaplib.IMAP4_SSL) -> str:
    """Return the name of Gmail's "All Mail" folder, which changes with the account language."""
    _, folder_lines = imap.list()
    for folder_line in folder_lines:
        folder_description = folder_line.decode()
        if "\\All" in folder_description:
            return folder_description.split(' "/" ')[-1]
    raise RuntimeError('Gmail has no "All Mail" folder: check that IMAP can see it in the Gmail settings')


def search_quote_subjects(imap: imaplib.IMAP4_SSL, since: date) -> list[bytes]:
    """Return the UIDs of emails since the date whose subject has a quote keyword."""
    gmail_query = "subject:(" + " OR ".join(SUBJECT_KEYWORDS) + ")"
    # Non-ASCII search text must go as an IMAP literal, which imaplib appends to the command.
    imap.literal = gmail_query.encode()
    _, search_response = imap.uid("SEARCH", "CHARSET", "UTF-8", "SINCE", imap_date(since), "X-GM-RAW")
    return search_response[0].split()


def imap_date(day: date) -> str:
    """Format a date the way IMAP expects it, like 11-Dec-2026."""
    return f"{day.day:02d}-{IMAP_MONTHS[day.month - 1]}-{day.year}"


def fetch_headers(imap: imaplib.IMAP4_SSL, uids: list[bytes]) -> Iterator[tuple[bytes, str, EmailMessage]]:
    """Yield the UID, Gmail labels and headers of each email, asking the server in batches."""
    for batch_start in range(0, len(uids), FETCH_BATCH_SIZE):
        uid_batch = b",".join(uids[batch_start:batch_start + FETCH_BATCH_SIZE])
        _, fetch_response = imap.uid("FETCH", uid_batch, "(X-GM-LABELS BODY.PEEK[HEADER])")
        for response_part in fetch_response:
            # The server also sends closing parentheses as plain bytes; only tuples carry an email.
            if isinstance(response_part, tuple):
                yield parse_header_response(response_part)


def parse_header_response(response_part: tuple[bytes, bytes]) -> tuple[bytes, str, EmailMessage]:
    """Split one FETCH answer into the email's UID, its Gmail labels and its parsed headers."""
    response_line, header_bytes = response_part
    uid = UID_IN_RESPONSE.search(response_line).group(1)
    labels_match = LABELS_IN_RESPONSE.search(response_line)
    labels = labels_match.group(1).decode(errors="replace") if labels_match else ""
    headers = BytesHeaderParser(policy=policy.default).parsebytes(header_bytes)
    return uid, labels, headers


def is_unhandled(uid: bytes, labels: str, headers: EmailMessage, store_address: str) -> bool:
    """Tell whether an email still needs the agent: no agent label, not sent, and may be a request."""
    if AGENT_LABEL_PREFIX in labels or SENT_LABEL in labels:
        return False
    skip_reason = reason_to_skip(headers, store_address)
    if skip_reason is not None:
        LOGGER.debug("email %s skipped: %s", uid.decode(), skip_reason)
        return False
    return True


def download_email(imap: imaplib.IMAP4_SSL, uid: bytes) -> IncomingEmail | None:
    """Download one email and unpack it, or return None when it cannot be unpacked."""
    _, fetch_response = imap.uid("FETCH", uid, "(BODY.PEEK[])")
    raw_email = fetch_response[0][1]
    try:
        return parse_email(raw_email)
    # Pydantic's ValidationError is a ValueError too, so this also covers a broken envelope.
    except ValueError as parse_error:
        LOGGER.warning("email %s could not be unpacked: %s", uid.decode(), parse_error)
        return None


def create_agent_labels(settings: Settings) -> None:
    """Create the agent's labels in Gmail, leaving alone the ones that already exist."""
    with gmail_connection(settings) as imap:
        for agent_label in AgentLabel:
            status, create_response = imap.create(agent_label)
            if status != "OK" and LABEL_ALREADY_EXISTS not in create_response[0]:
                raise RuntimeError(f"could not create the Gmail label {agent_label}: {create_response[0]!r}")


def label_email(settings: Settings, message_id: str, agent_label: AgentLabel) -> None:
    """Add one agent label to the email with this Message-ID, without archiving it or marking it as read."""
    with gmail_connection(settings) as imap:
        # Labels can only change in read-write mode; no body is downloaded, so nothing gets marked as read.
        imap.select(all_mail_folder(imap))
        email_uids = find_by_message_id(imap, message_id)
        if not email_uids:
            raise LookupError(f"no email with Message-ID {message_id} in Gmail")
        imap.uid("STORE", b",".join(email_uids), "+X-GM-LABELS", f'("{agent_label}")')


def find_by_message_id(imap: imaplib.IMAP4_SSL, message_id: str) -> list[bytes]:
    """Return the UIDs of the emails whose Message-ID header is this one."""
    # The Message-ID comes from outside: sent as a literal it can never be read as part of the command.
    imap.literal = message_id.encode()
    _, search_response = imap.uid("SEARCH", "CHARSET", "UTF-8", "HEADER", "Message-ID")
    return search_response[0].split()
