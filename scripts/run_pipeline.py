"""Run the pipeline on one saved email: read, extract, check, search Bling and online, build the quote, hand it to Dimas.

A saved .eml holds the same raw bytes the Gmail stage hands over, so this runs
the same code without touching the mailbox: no label is set and nothing is
sent by this script. What to do with each grounding problem is for pipeline.py
(stage 7) to decide; here any problem stops the run. Customer data (CNPJ,
address) is not printed, only saved with the rest of the run in
data/pipeline_runs/<email>.json and in the file handed to Dimas, in
QUOTE_INBOX_DIR: a running Dimas sends that quote to the owner's chat. Each
item left for the internet costs one SerpApi search.
Usage, from the project root: uv run python scripts/run_pipeline.py data/emails/<email>.eml
"""

import argparse
import logging
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from budgetagent.extraction.grounding import grounding_problems
from budgetagent.extraction.item_extractor import extract_quote_request
from budgetagent.extraction.request_schema import QuoteRequest, RequestedItem
from budgetagent.handoff.dimas_inbox import hand_to_dimas
from budgetagent.handoff.handoff_builder import build_quote_handoff
from budgetagent.inbox.email_parser import parse_email
from budgetagent.inbox.email_schema import IncomingEmail
from budgetagent.inbox.email_text import email_as_text
from budgetagent.settings import Settings, load_settings
from budgetagent.sourcing.bling_search import find_in_bling
from budgetagent.sourcing.match_schema import MatchResult
from budgetagent.sourcing.online_search import find_online
from budgetagent.sourcing.pick_schema import OnlinePick, PickResult
from budgetagent.sourcing.quote_builder import build_quote
from budgetagent.sourcing.quote_schema import Quote

RUNS_FOLDER = Path("data/pipeline_runs")
# The quote is dated by the store's calendar, whatever time zone the machine runs in.
STORE_TIME_ZONE = ZoneInfo("America/Sao_Paulo")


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
    quote = run_quote_building(settings, incoming_email, pipeline_run)
    hand_quote_to_dimas(settings, incoming_email, quote)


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


def run_quote_building(settings: Settings, incoming_email: IncomingEmail, pipeline_run: PipelineRun) -> Quote:
    """Price what the searches found into a quote and print its lines, its total and what is left out of it."""
    quote = build_quote(
        issued_on=datetime.now(STORE_TIME_ZONE).date(),
        customer_email=incoming_email.sender_address,
        quote_request=pipeline_run.quote_request,
        bling_result=pipeline_run.bling_result,
        online_result=pipeline_run.online_result,
        markup_percent=settings.online_markup_percent,
    )
    print(f"\n5. orçamento (markup da internet: {quote.markup_percent}%): "
          f"{len(quote.lines)} linhas, total R$ {quote.items_total}")
    for line in quote.lines:
        print(f"   [{line.price_source.value}] {line.quantity} {line.unit} {line.description!r} "
              f"× R$ {line.unit_price} = R$ {line.line_total}")
    for item in quote.unpriced_items:
        print(f"   fora do PDF, pro dono cotar à mão: {item.description!r}")
    return quote


def hand_quote_to_dimas(settings: Settings, incoming_email: IncomingEmail, quote: Quote) -> None:
    """Drop the quote, with its email's reference, in Dimas's inbox folder; Dimas prints the PDF and sends it."""
    handoff = build_quote_handoff(incoming_email, quote, settings.gmail_user)
    handoff_path = hand_to_dimas(handoff, settings.quote_inbox_dir)
    print(f"\n6. entregue ao Dimas: {handoff_path}")


if __name__ == "__main__":
    main()
