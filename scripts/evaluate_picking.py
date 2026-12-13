"""Measure the online picking step against known answers, on saved Google Shopping listings and the real LLM.

The items are the ones a pipeline run left for the internet (data/pipeline_runs/<email>.json).
They and their listings are searched once and saved in data/online_offers/<email>.json, so the
rounds spend no SerpApi searches, every model judges the same listings, and a new pipeline run
does not change the case. The right answers are in
data/expected_picks/<email>.json: for each item, the listing titles accepted, the titles known
to be wrong, the range a believable unit price falls in, and whether "nothing" is also fine.
Each item ends up as one of:
- ok: an accepted listing at a believable unit price, or nothing when that is fine;
- wrong: a listing known to be wrong, the worst outcome (a wrong item in the quote);
- wrong price: an accepted listing whose unit price is not believable (a pack title on a one-piece price);
- missed: nothing, when an accepted listing was in the list (the owner prices it by hand);
- unjudged: a listing the answer key does not mention yet: judge it and add it to the key;
- no answer: no model gave a valid answer.
Usage, from the project root: uv run python scripts/evaluate_picking.py [--model MODEL] [--rounds N]
"""

import argparse
import logging
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from budgetagent.extraction.request_schema import RequestedItem
from budgetagent.llm.openrouter_client import AllModelsFailedError
from budgetagent.settings import Settings, load_settings
from budgetagent.sourcing.match_schema import MatchResult
from budgetagent.sourcing.offer_picker import choose_offer, pick_offers
from budgetagent.sourcing.offer_schema import OnlineOffer
from budgetagent.sourcing.pick_schema import OnlinePick
from budgetagent.sourcing.serpapi_client import search_offers
from openrouter_spending import openrouter_usage
from run_pipeline import purchase_text

PIPELINE_RUNS = Path("data/pipeline_runs")
SAVED_OFFERS = Path("data/online_offers")
PICKING_ANSWER_KEYS = Path("data/expected_picks")
DEFAULT_ROUNDS = 3


class ExpectedPick(BaseModel):
    """The right answer for one item."""

    description: str
    accepted_titles: list[str]
    wrong_titles: list[str]
    # Lowest and highest believable price for one of the customer's units.
    unit_price_range: tuple[Decimal, Decimal]
    null_is_acceptable: bool
    comment: str


class PickingAnswerKey(BaseModel):
    """The right answers for the items one email left for the internet."""

    draft: bool
    items: list[ExpectedPick]


class SavedPipelineRun(BaseModel):
    """The only part of a saved pipeline run this evaluation reads."""

    bling_result: MatchResult


class SavedSearch(BaseModel):
    """The items one email left for the internet and the listings found for each, saved once."""

    items: list[RequestedItem]
    offers_by_description: dict[str, list[OnlineOffer]]


class Case(BaseModel):
    """One email's items left for the internet, their listings and the right answer for each."""

    name: str
    items: list[RequestedItem]
    offers_by_description: dict[str, list[OnlineOffer]]
    answer_key: PickingAnswerKey


def main() -> None:
    """Run every case for the chosen model, printing each item that is not ok, then a summary."""
    arguments = command_line_arguments()
    logging.basicConfig(level=logging.WARNING, format="    log: %(message)s")
    # httpx logs every URL at INFO, and the SerpApi key travels in the URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = load_settings()
    model = arguments.model or settings.matching_llm_models[0]
    single_model_settings = settings.model_copy(update={"matching_llm_models": [model]})
    cases = [load_case(settings, key_path) for key_path in sorted(PICKING_ANSWER_KEYS.glob("*.json"))]
    print(f"modelo: {model}, {arguments.rounds} rodadas por caso\n")
    spent_before = openrouter_usage(settings)
    outcome_counts: Counter[str] = Counter()
    seconds_per_call: list[float] = []
    for case in cases:
        for round_number in range(1, arguments.rounds + 1):
            outcomes = run_case(single_model_settings, case, seconds_per_call)
            outcome_counts.update(outcome for outcome, _ in outcomes)
            print_round(case.name, round_number, outcomes)
    print_summary(outcome_counts, seconds_per_call, openrouter_usage(settings) - spent_before)


def command_line_arguments() -> argparse.Namespace:
    """Read the model to test and how many rounds to run."""
    parser = argparse.ArgumentParser(description="Measure the online picking against known answers.")
    parser.add_argument("--model", help="OpenRouter model id; default: the first one in MATCHING_LLM_MODELS")
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    return parser.parse_args()


def load_case(settings: Settings, answer_key_path: Path) -> Case:
    """Load an answer key with its saved items and listings."""
    answer_key = PickingAnswerKey.model_validate_json(answer_key_path.read_text())
    saved_search = load_saved_search(settings, answer_key_path.stem)
    return Case(name=answer_key_path.stem, items=saved_search.items, offers_by_description=saved_search.offers_by_description, answer_key=answer_key)


def load_saved_search(settings: Settings, email_name: str) -> SavedSearch:
    """Return the saved items and listings, searching and saving them the first time (one SerpApi search per item)."""
    saved_search_path = SAVED_OFFERS / f"{email_name}.json"
    if saved_search_path.exists():
        return SavedSearch.model_validate_json(saved_search_path.read_text())
    pipeline_run = SavedPipelineRun.model_validate_json((PIPELINE_RUNS / f"{email_name}.json").read_text())
    items = pipeline_run.bling_result.not_found
    offers_by_description = {}
    for item in items:
        print(f"buscando na SerpApi: {item.description!r}")
        offers_by_description[item.description] = search_offers(settings.serpapi_api_key, item.description)
    saved_search = SavedSearch(items=items, offers_by_description=offers_by_description)
    SAVED_OFFERS.mkdir(parents=True, exist_ok=True)
    saved_search_path.write_text(saved_search.model_dump_json(indent=1))
    return saved_search


def run_case(settings: Settings, case: Case, seconds_per_call: list[float]) -> list[tuple[str, str]]:
    """Pick a listing for each item of one email and return each item's outcome with a line describing it."""
    expected_by_description = {expected.description: expected for expected in case.answer_key.items}
    outcomes = []
    for item in case.items:
        offers = case.offers_by_description[item.description]
        started_at = time.monotonic()
        try:
            pick = choose_offer(pick_offers(settings, item, offers), item, offers) if offers else None
        except AllModelsFailedError:
            outcomes.append(("no answer", f"{item.description[:50]!r}: the model gave no valid answer"))
            continue
        seconds_per_call.append(time.monotonic() - started_at)
        outcomes.append(item_outcome(item, expected_by_description[item.description], pick))
    return outcomes


def item_outcome(item: RequestedItem, expected: ExpectedPick, pick: OnlinePick | None) -> tuple[str, str]:
    """Compare the listing chosen for one item with its right answer."""
    label = f"{item.description[:50]!r}"
    if pick is None:
        if expected.accepted_titles and not expected.null_is_acceptable:
            return "missed", f"{label} → nada, esperado: {expected.comment}"
        return "ok", f"{label} → nada"
    similar = f" [similar: {pick.similar_note}]" if pick.similar_note else ""
    chosen = f"{label} → {pick.offer.title} | R$ {pick.offer.price}{purchase_text(pick)}{similar}"
    if pick.offer.title in expected.wrong_titles:
        return "wrong", f"{chosen}, esperado: {expected.comment}"
    if pick.offer.title not in expected.accepted_titles:
        return "unjudged", chosen
    lowest_price, highest_price = expected.unit_price_range
    if not lowest_price <= pick.unit_price <= highest_price:
        return "wrong price", f"{chosen}, preço por unidade fora de R$ {lowest_price}–{highest_price}"
    return "ok", chosen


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
    for outcome in ("ok", "wrong", "wrong price", "missed", "unjudged", "no answer"):
        print(f"    {outcome}: {outcome_counts[outcome]}/{total_items}")
    if seconds_per_call:
        print(f"    tempo por chamada: média {sum(seconds_per_call) / len(seconds_per_call):.1f} s, máximo {max(seconds_per_call):.1f} s")
        print(f"    gasto: US$ {dollars_spent:.4f} ({len(seconds_per_call)} chamadas, US$ {dollars_spent / len(seconds_per_call):.5f} por chamada)")


if __name__ == "__main__":
    main()
