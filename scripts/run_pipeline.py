"""Run the pipeline stages built so far on one saved email: read, extract, check, search Bling, search online.

A saved .eml holds the same raw bytes the Gmail stage hands over, so this runs
the same code without touching the mailbox: no label is set and nothing is
sent. What to do with each grounding problem is for pipeline.py (stage 7) to
decide; here any problem stops the run. Customer data (CNPJ, address) is not
printed, only saved with the rest of the run in data/pipeline_runs/<email>.json.
Each item left for the internet costs one SerpApi search.
Usage, from the project root: uv run python scripts/run_pipeline.py data/emails/<email>.eml
"""

import argparse
import logging
import time
from pathlib import Path

from pydantic import BaseModel

from budgetagent.extraction.grounding import grounding_problems
from budgetagent.extraction.item_extractor import extract_quote_request
from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.inbox.email_parser import parse_email
from budgetagent.inbox.email_schema import IncomingEmail
from budgetagent.inbox.email_text import email_as_text
from budgetagent.settings import Settings, load_settings
from budgetagent.sourcing.bling_search import find_in_bling
from budgetagent.sourcing.match_schema import MatchResult
from budgetagent.sourcing.online_search import find_online
from budgetagent.sourcing.pick_schema import OnlinePick, PickResult

RUNS_FOLDER = Path("data/pipeline_runs")


class PipelineRun(BaseModel):
    """What each stage produced for one email."""

    quote_request: QuoteRequest
    bling_result: MatchResult
    online_result: PickResult


def main() -> None:
    """Run every stage built so far on the chosen email, printing what each one produced."""
    eml_path = command_line_arguments().eml_path
    logging.basicConfig(level=logging.WARNING, format="    log: %(message)s")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    # httpx logs every URL at INFO, and the SerpApi key travels in the URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = load_settings()
    incoming_email = parse_email(eml_path.read_bytes())
    quote_request = run_extraction(settings, incoming_email)
    if not quote_request.is_customer_quote_request:
        print("não é pedido de orçamento: o pipeline poria a label 'ignorado' e pararia aqui")
        return
    if not passes_grounding(quote_request, incoming_email):
        return
    bling_result = run_bling_search(settings, quote_request)
    online_result = run_online_search(settings, bling_result.not_found)
    run_path = RUNS_FOLDER / f"{eml_path.stem}.json"
    RUNS_FOLDER.mkdir(parents=True, exist_ok=True)
    pipeline_run = PipelineRun(quote_request=quote_request, bling_result=bling_result, online_result=online_result)
    run_path.write_text(pipeline_run.model_dump_json(indent=2))
    print(f"\nsalvo em {run_path}")


def command_line_arguments() -> argparse.Namespace:
    """Read which saved email to run."""
    parser = argparse.ArgumentParser(description="Run the stages built so far on one saved email.")
    parser.add_argument("eml_path", type=Path, help="a saved email, like data/emails/<email>.eml")
    return parser.parse_args()


def run_extraction(settings: Settings, incoming_email: IncomingEmail) -> QuoteRequest:
    """Turn the email into clean text, let the extraction models read it, and print the items."""
    started_at = time.monotonic()
    quote_request = extract_quote_request(settings, email_as_text(incoming_email))
    print(f"1. extração ({time.monotonic() - started_at:.0f} s): pedido={quote_request.is_customer_quote_request}, {len(quote_request.items)} itens")
    for item_number, item in enumerate(quote_request.items, start=1):
        print(f"   {item_number}. {item.description} | {item.quantity} {item.unit}")
    if quote_request.suspicious_instructions:
        print(f"   instruções suspeitas: {quote_request.suspicious_instructions}")
    return quote_request


def passes_grounding(quote_request: QuoteRequest, incoming_email: IncomingEmail) -> bool:
    """Check that everything extracted is in the original email, printing any problem."""
    problems = grounding_problems(quote_request, incoming_email)
    print(f"\n2. grounding: {'ok' if not problems else f'{len(problems)} problemas, parando'}")
    for problem in problems:
        print(f"   {problem}")
    return not problems


def run_bling_search(settings: Settings, quote_request: QuoteRequest) -> MatchResult:
    """Search the store catalog for the items and print what was found and what is left."""
    started_at = time.monotonic()
    bling_result = find_in_bling(settings, quote_request.items)
    print(f"\n3. busca no Bling ({time.monotonic() - started_at:.0f} s): {len(bling_result.found)} achados, {len(bling_result.not_found)} pra internet")
    for match in bling_result.found:
        similar = f"  [similar: {match.similar_note}]" if match.similar_note else ""
        print(f"   {match.item.quantity} {match.item.unit} {match.item.description!r} → {match.product.name} | R$ {match.product.price}{similar}")
    for item in bling_result.not_found:
        print(f"   pra internet: {item.description!r}")
    return bling_result


def run_online_search(settings: Settings, items: list[RequestedItem]) -> PickResult:
    """Search Google Shopping for the items Bling did not have and print the chosen listings."""
    started_at = time.monotonic()
    online_result = find_online(settings, items)
    print(f"\n4. busca na internet ({time.monotonic() - started_at:.0f} s, {len(items)} buscas na SerpApi): "
          f"{len(online_result.found)} achados, {len(online_result.not_found)} pro dono cotar à mão")
    for pick in online_result.found:
        similar = f"  [similar: {pick.similar_note}]" if pick.similar_note else ""
        print(f"   {pick.item.description!r} → {pick.offer.title} | {pick.offer.store} | R$ {pick.offer.price}{purchase_text(pick)}{similar}")
    for item in online_result.not_found:
        print(f"   sem preço: {item.description!r}")
    return online_result


def purchase_text(pick: OnlinePick) -> str:
    """Say how many listings of a kit the store buys and what one unit then costs; nothing for a single piece."""
    if pick.units_per_listing == 1:
        return ""
    return f" (anúncio de {pick.units_per_listing} un., comprar {pick.listings_to_buy} → R$ {pick.unit_price:.2f} por {pick.item.unit})"


if __name__ == "__main__":
    main()
