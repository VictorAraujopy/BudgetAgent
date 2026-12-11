"""Decide from the headers alone whether an email can be a new quote request.

Emails sent by the store itself, newsletters, automatic notifications and
replies or forwards are skipped here, without downloading them or spending an
LLM call. Whether what remains is really a customer asking for prices is the
LLM's call, later.
"""

import re
from email.message import EmailMessage
from email.utils import parseaddr

REPLY_OR_FORWARD_PREFIX = re.compile(r"^\s*(re|res|resp|enc|fw|fwd|tr)\s*:", re.IGNORECASE)
AUTOMATED_SENDER = re.compile(r"no-?reply|nao-?responda|naoresponda|mailer-daemon|postmaster", re.IGNORECASE)
BULK_PRECEDENCE_VALUES = frozenset({"bulk", "list", "junk"})


def reason_to_skip(headers: EmailMessage, store_address: str) -> str | None:
    """Return why an email cannot be a new quote request, or None when it can be one."""
    if sender_address(headers) == store_address.lower():
        return "sent by the store"
    if is_newsletter(headers):
        return "newsletter"
    if is_automated(headers):
        return "automated message"
    if is_reply_or_forward(headers):
        return "reply or forward"
    return None


def sender_address(headers: EmailMessage) -> str:
    """Return the sender's email address in lower case."""
    sender_name, address = parseaddr(str(headers.get("From", "")))
    return address.lower()


def is_newsletter(headers: EmailMessage) -> bool:
    """Tell whether the email was sent to a mailing list, as newsletters are."""
    precedence = str(headers.get("Precedence", "")).strip().lower()
    return "List-Unsubscribe" in headers or "List-Id" in headers or precedence in BULK_PRECEDENCE_VALUES


def is_automated(headers: EmailMessage) -> bool:
    """Tell whether a system sent the email instead of a person."""
    auto_submitted = str(headers.get("Auto-Submitted", "no")).strip().lower()
    return auto_submitted != "no" or AUTOMATED_SENDER.search(sender_address(headers)) is not None


def is_reply_or_forward(headers: EmailMessage) -> bool:
    """Tell whether the email answers or forwards an earlier one."""
    subject = str(headers.get("Subject", ""))
    return "In-Reply-To" in headers or REPLY_OR_FORWARD_PREFIX.match(subject) is not None
