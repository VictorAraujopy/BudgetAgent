"""Run the whole Bling search, on the real Bling and the real LLM, for the items of the answer keys.

The items come from data/expected/*.json (the extraction's answer keys), so a
mistake of the extraction never shows up here. Each result is printed and
saved to data/bling_search/<email>.json for a closer look.
Usage, from the project root: uv run python scripts/search_bling.py
"""

import logging
import time
from pathlib import Path

from budgetagent.extraction.request_schema import QuoteRequest
from budgetagent.settings import load_settings
from budgetagent.sourcing.bling_search import find_in_bling
from budgetagent.sourcing.match_schema import MatchResult

ANSWER_KEYS = Path("data/expected")
RESULTS_FOLDER = Path("data/bling_search")


def main() -> None:
    """Search Bling for the items of every answer key, printing and saving each result."""
    logging.basicConfig(level=logging.WARNING, format="    log: %(message)s")
    settings = load_settings()
    RESULTS_FOLDER.mkdir(parents=True, exist_ok=True)
    for answer_key_path in sorted(ANSWER_KEYS.glob("*.json")):
        items = QuoteRequest.model_validate_json(answer_key_path.read_text()).items
        started_at = time.monotonic()
        result = find_in_bling(settings, items)
        print(f"\n== {answer_key_path.stem}: {len(items)} itens, {time.monotonic() - started_at:.0f} s")
        print_result(result)
        (RESULTS_FOLDER / answer_key_path.name).write_text(result.model_dump_json(indent=2))


def print_result(result: MatchResult) -> None:
    """Print each found item with its product and price, then the items left for the internet."""
    for match in result.found:
        similar = f"  [similar: {match.similar_note}]" if match.similar_note else ""
        print(f"  achado: {match.item.description!r} → {match.product.name} | R$ {match.product.price}{similar}")
    for item in result.not_found:
        print(f"  não achado: {item.description!r}")


if __name__ == "__main__":
    main()
