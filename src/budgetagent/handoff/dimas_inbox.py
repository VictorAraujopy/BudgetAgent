"""Hand a quote to Dimas: one JSON file per email in Dimas's inbox folder, which Dimas reads between its polls.

The file is written under a temporary name and renamed when complete: a rename
inside one folder is atomic, so Dimas never reads half a file, and it only
reads names ending in .json. The name comes from the email's Message-ID, so
handing the same email over again replaces the file instead of making a second
quote (Dimas also refuses a Message-ID it already stored). The folder belongs
to Dimas, which creates it: when it is missing, the path is wrong.
"""

import hashlib
from pathlib import Path

from budgetagent.handoff.handoff_schema import QuoteHandoff

FILE_NAME_PREFIX = "quote-"
# 16 hex digits of the hash: two emails would need billions of quotes to collide.
FILE_NAME_HASH_LENGTH = 16
TEMPORARY_SUFFIX = ".tmp"


class DimasInboxMissingError(RuntimeError):
    """Dimas's inbox folder is not where QUOTE_INBOX_DIR says."""


def hand_to_dimas(handoff: QuoteHandoff, inbox_folder: Path) -> Path:
    """Write the handoff into Dimas's inbox folder, whole or not at all, and return the file's path."""
    if not inbox_folder.is_dir():
        raise DimasInboxMissingError(
            f"Dimas's inbox folder {inbox_folder} does not exist: check QUOTE_INBOX_DIR, and start Dimas once to create it"
        )
    final_path = inbox_folder / handoff_file_name(handoff.email.message_id)
    temporary_path = final_path.with_name(final_path.name + TEMPORARY_SUFFIX)
    # The quote carries customer data (e-mail, CNPJ, address): readable by this user only.
    temporary_path.touch(mode=0o600)
    temporary_path.write_text(handoff.model_dump_json(indent=2))
    temporary_path.replace(final_path)
    return final_path


def handoff_file_name(message_id: str) -> str:
    """Name the file after a hash of the Message-ID: the same for one email, and safe in any file system."""
    message_digest = hashlib.sha256(message_id.encode()).hexdigest()
    return f"{FILE_NAME_PREFIX}{message_digest[:FILE_NAME_HASH_LENGTH]}.json"
