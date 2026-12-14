"""Link that opens one email in the store's Gmail, for the owner to read the customer's request.

Gmail has no link by Message-ID, but its search has: rfc822msgid:<id> finds
exactly that email. authuser picks the store's account when the browser is
signed in to more than one.
"""

from urllib.parse import quote

GMAIL_WEB_URL = "https://mail.google.com/mail/"


def gmail_link(account_address: str, message_id: str) -> str:
    """Return a link to a Gmail search that finds only this email, in the given account."""
    # Message-IDs come between angle brackets; the search takes the id alone.
    bare_message_id = message_id.strip().strip("<>")
    search_text = quote(f"rfc822msgid:{bare_message_id}", safe="")
    account = quote(account_address, safe="")
    return f"{GMAIL_WEB_URL}?authuser={account}#search/{search_text}"
