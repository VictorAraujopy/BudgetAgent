"""Measure the matching step against known answers, on the real catalog and the real LLM.

The items come from data/expected/*.json (the extraction's answer keys); the
right product for each item is in data/expected_matches/*.json: the Bling ids
accepted for it (empty when the store does not have it) and whether "nothing
fits" is also fine. The catalog is read once; every case runs several rounds.
Each item ends up as one of:
- ok: an accepted product, or "nothing fits" when that is acceptable;
- wrong: a product that is not accepted, the worst outcome (a wrong item in the quote);
- missed: "nothing fits" when the store has it (the item goes to the internet search);
- rejected: the LLM picked a line the code refused (not in the catalog, or a name that does not match that line).
Usage, from the project root: uv run python scripts/evaluate_matching.py [--model MODEL] [--rounds N]
"""

import argparse
import logging
import time
from collections import Counter
from pathlib import Path

import httpx
from pydantic import BaseModel

from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.llm.openrouter_client import AllModelsFailedError
from budgetagent.settings import Settings, load_settings
from budgetagent.sourcing.bling_auth import ensure_fresh_tokens
from budgetagent.sourcing.bling_client import fetch_catalog
from budgetagent.sourcing.catalog_schema import Catalog
from budgetagent.sourcing.match_schema import MatchAnswer, MatchResult
from budgetagent.sourcing.product_matcher import confirm_matches, pick_products

EXTRACTION_ANSWER_KEYS = Path("data/expected")
MATCHING_ANSWER_KEYS = Path("data/expected_matches")
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
DEFAULT_ROUNDS = 3


class ExpectedMatch(BaseModel):
    """The right answer for one item."""

    item_number: int
    description: str
    accepted_bling_ids: list[int]
    null_is_acceptable: bool
    comment: str


class MatchingAnswerKey(BaseModel):
    """The right answers for the items of one email."""

    draft: bool
    items: list[ExpectedMatch]


class Case(BaseModel):
    """One email's items and the right product for each."""

    name: str
    items: list[RequestedItem]
    answer_key: MatchingAnswerKey


def main() -> None:
    """Run every case for the chosen model, printing each item that is not ok, then a summary."""
    arguments = command_line_arguments()
    logging.basicConfig(level=logging.WARNING, format="    log: %(message)s")
    settings = load_settings()
    model = arguments.model or settings.matching_llm_models[0]
    single_model_settings = settings.model_copy(update={"matching_llm_models": [model]})
    catalog = fetch_catalog(ensure_fresh_tokens(settings).access_token)
    cases = all_cases()
    warn_about_unknown_ids(cases, catalog)
    print(f"modelo: {model}, {arguments.rounds} rodadas por caso, catálogo com {len(catalog.products)} produtos\n")
    spent_before = openrouter_usage(settings)
    outcome_counts: Counter[str] = Counter()
    seconds_per_call: list[float] = []
    for case in cases:
        for round_number in range(1, arguments.rounds + 1):
            started_at = time.monotonic()
            outcomes = run_case(single_model_settings, case, catalog)
            seconds_per_call.append(time.monotonic() - started_at)
            outcome_counts.update(outcome for outcome, _ in outcomes)
            print_round(case.name, round_number, outcomes)
    print_summary(outcome_counts, seconds_per_call, openrouter_usage(settings) - spent_before)


def command_line_arguments() -> argparse.Namespace:
    """Read the model to test and how many rounds to run."""
    parser = argparse.ArgumentParser(description="Measure the matching against known answers.")
    parser.add_argument("--model", help="OpenRouter model id; default: the first one in MATCHING_LLM_MODELS")
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    return parser.parse_args()


def all_cases() -> list[Case]:
    """Return one case per email that has both answer keys."""
    cases = []
    for matching_key_path in sorted(MATCHING_ANSWER_KEYS.glob("*.json")):
        extraction_key_path = EXTRACTION_ANSWER_KEYS / matching_key_path.name
        items = QuoteRequest.model_validate_json(extraction_key_path.read_text()).items
        answer_key = MatchingAnswerKey.model_validate_json(matching_key_path.read_text())
        cases.append(Case(name=matching_key_path.stem, items=items, answer_key=answer_key))
    return cases


def warn_about_unknown_ids(cases: list[Case], catalog: Catalog) -> None:
    """Warn when an accepted id is no longer in the catalog: the product was removed or lost its price."""
    for case in cases:
        for expected in case.answer_key.items:
            for bling_id in expected.accepted_bling_ids:
                if catalog.find(bling_id) is None:
                    print(f"aviso: {case.name} item {expected.item_number}: id aceito {bling_id} não está no catálogo")


def run_case(settings: Settings, case: Case, catalog: Catalog) -> list[tuple[str, str]]:
    """Match one email's items and return each item's outcome with a line describing it."""
    try:
        answer = pick_products(settings, case.items, catalog)
    except AllModelsFailedError:
        return [("no answer", f"item {item_number}: the model gave no valid answer") for item_number in range(1, len(case.items) + 1)]
    result = confirm_matches(answer, case.items, catalog)
    return [
        item_outcome(item_number, item, expected, answer, result)
        for item_number, (item, expected) in enumerate(zip(case.items, case.answer_key.items), start=1)
    ]


def item_outcome(
    item_number: int, item: RequestedItem, expected: ExpectedMatch, answer: MatchAnswer, result: MatchResult
) -> tuple[str, str]:
    """Compare what happened to one item with its right answer."""
    match = next((found_match for found_match in result.found if found_match.item == item), None)
    label = f"item {item_number} {item.description[:50]!r}"
    if match is not None:
        if match.product.bling_id in expected.accepted_bling_ids:
            return "ok", f"{label} → {match.product.name}"
        return "wrong", f"{label} → {match.product.name}, esperado: {expected.comment}"
    picked_lines = [pick.line_number for pick in answer.picks if pick.item_number == item_number and pick.line_number is not None]
    if picked_lines:
        return "rejected", f"{label}: linha {picked_lines[-1]} recusada pela conferência"
    if not expected.accepted_bling_ids or expected.null_is_acceptable:
        return "ok", f"{label} → não achado"
    return "missed", f"{label} → não achado, esperado: {expected.comment}"


def openrouter_usage(settings: Settings) -> float:
    """Return how many dollars the OpenRouter key has spent so far."""
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"}
    response = httpx.get(OPENROUTER_KEY_URL, headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()["data"]["usage"]


def print_round(case_name: str, round_number: int, outcomes: list[tuple[str, str]]) -> None:
    """Print one line per round, plus one line per item that is not ok."""
    ok_count = sum(1 for outcome, _ in outcomes if outcome == "ok")
    print(f"[{case_name}] rodada {round_number}: {ok_count}/{len(outcomes)} ok")
    for outcome, description in outcomes:
        if outcome != "ok":
            print(f"    {outcome}: {description}")


def print_summary(outcome_counts: Counter[str], seconds_per_call: list[float], dollars_spent: float) -> None:
    """Print the count of each outcome, the time per call and the money spent."""
    total_items = sum(outcome_counts.values())
    print("\nresumo:")
    for outcome in ("ok", "wrong", "missed", "rejected", "no answer"):
        print(f"    {outcome}: {outcome_counts[outcome]}/{total_items}")
    print(f"    tempo por chamada: média {sum(seconds_per_call) / len(seconds_per_call):.0f} s, máximo {max(seconds_per_call):.0f} s")
    print(f"    gasto: US$ {dollars_spent:.4f} ({len(seconds_per_call)} chamadas, US$ {dollars_spent / len(seconds_per_call):.4f} por chamada)")


if __name__ == "__main__":
    main()
