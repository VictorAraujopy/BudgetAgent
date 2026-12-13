"""Check that a text the LLM copied back is the text it was shown.

The LLM points at things by number (a catalog line, a search result) and copies
their text next to the number. A changed digit lands on another real thing; the
copied text catches it, because the text then belongs to a different number.
"""


def is_faithful_copy(original: str, copied: str | None) -> bool:
    """Compare two texts ignoring case and spacing, the only slips a faithful copy may have."""
    if copied is None:
        return False
    return " ".join(original.casefold().split()) == " ".join(copied.casefold().split())
