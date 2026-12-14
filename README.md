# BudgetAgent

An agent that reads the quote requests an electrical supply store receives by email, understands what the customer asked for and builds the quote. The quote is handed to [DimasAgent](https://github.com/VictorAraujopy/DimasAgent), the store team's Telegram assistant, which prints the PDF, sends it to the store owner and changes it when asked.

## How it works

```
Gmail → filter → clean text → LLM → request (JSON) → grounding check → store catalog search → online price search → quote → handoff to Dimas
```

1. **Collection:** on every cycle the agent searches Gmail (IMAP) for emails with a quote keyword in the subject (`orçamento`, `cotação`, `proposta` and their variants), starting from a configured date. Access is read-only: nothing is moved or marked as read. The only change the agent makes is adding one of its own labels (`BudgetAgent/processado`, `BudgetAgent/ignorado` or `BudgetAgent/falhou`), which records what has already been handled.
2. **Filter:** based on the headers, emails that cannot be a new request are skipped: those sent by the store itself, newsletters, automated messages, replies and forwards.
3. **Clean text:** the email body is turned into markdown, keeping item tables, followed by the text of each attached PDF. Links lose their tracking parameters, and email addresses and phone numbers are masked before anything leaves the machine.
4. **Extraction:** an LLM (through OpenRouter) returns the request as JSON validated with Pydantic. It says whether this really is a customer asking for prices and lists the items (description, quantity, unit, reference link), the billing CNPJ and any notes.
5. **Grounding check:** the code checks that every description, link and CNPJ the LLM returned exists in the original email.
6. **Store catalog search:** the agent reads the store's active products that have a price from Bling (the store's ERP, read-only). An LLM gets the catalog as numbered lines with product names only, plus the requested items, and picks a product for each item, or none. The code accepts a pick only when that line exists and the name the LLM copied is the name on it, and then takes the price from Bling. An equivalent product (another brand, same specification) comes marked as such.
7. **Online price search:** each item the store does not carry is searched on Google Shopping Brazil (through SerpApi). An LLM gets the item and the numbered listing titles, with no price, store or link, and says which listings are the product, exact or equivalent, and how many units each one holds (a kit of 10, a 50 m roll). The code accepts a listing only when its number exists, the copied title is its title and the unit count is written in it. It prices each one for the requested quantity in whole listings (3 m from 2 m rolls means buying 2), leaves out prices per piece far below the typical one, and chooses the cheapest, exact before equivalent. Items with no accepted listing are left for the owner to price by hand.
8. **Quote:** the code builds the quote in the order of the customer's email: store products at the Bling price, online items at the cheapest cost plus a markup (`ONLINE_MARKUP_PERCENT`), rounded to cents. Each online line keeps where its price was seen (store, listing title, link, listing price, kit size and how many to buy) and the quote keeps the markup used. Prices never go through an LLM.
9. **Handoff to Dimas:** the quote, with the email's Message-ID, subject, date and a link that opens it in the store's Gmail, is written as one JSON file into Dimas's inbox folder (`QUOTE_INBOX_DIR`), under a temporary name renamed when complete, so Dimas never reads a file half written. The file is named after the email, so handing the same email again replaces it. The contract is `handoff/handoff_schema.py` plus `sourcing/quote_schema.py`; Dimas keeps a copy of both and puts aside any file that does not match.

## Status

| Stage | Status |
|---|---|
| Collection, filter and Gmail labels | done |
| Clean text (body + PDF attachments) | done |
| LLM extraction + grounding check | done |
| Store catalog search (Bling) | done |
| Online price search (Google Shopping) | done |
| Quote building and handoff to Dimas | done |
| Continuous loop and deployment | in progress |

## Privacy and security

- **Masked contact data:** customers' email addresses and phone numbers are replaced by placeholders before the text reaches the LLM.
- **No retention at the LLM:** every request demands a zero data retention (ZDR) provider running the model at bf16 or fp8. Only the models in the configured lists are used.
- **Prices never reach the LLM:** the catalog search and the online search send product names, listing titles and line numbers only, never a price, a store or a quantity. Prices come from Bling or from the listing, and the code does the math.
- **Online search sends the item description only:** no customer data goes to SerpApi. Its key travels in the request URL, so HTTP logging stays off and network errors are reported without the URL.
- **Prompt injection defense:**
  - the email, and later the requested items, are fenced by a tag with a random code, new on every call;
  - the LLM has a field to report suspicious instructions;
  - the code checks the extraction against the original email, every product pick against the catalog and every listing pick against the search results.
- **Least access:** read-only on Gmail plus the agent's own labels; read-only on Bling (GET requests only, an app with view-only scopes).
- **Handoff file:** it carries customer data (email address, CNPJ, delivery address), so it is written readable by its owner only, into Dimas's own folder, and Dimas deletes it once stored. The agent itself never talks to Telegram.
- **Secrets and real data stay out of git:** secrets live only in `.env`, the Bling tokens only in `data/bling/`, and real customer emails only in `data/`. Tests use invented data.

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- A Gmail account with IMAP enabled and an app password
- An [OpenRouter](https://openrouter.ai) API key, ideally with a spending limit
- A private app in the store's Bling account with view-only scopes (products, product categories, stock) and the redirect URL `http://localhost:8765/callback`
- A [SerpApi](https://serpapi.com) API key (the free plan has 250 searches a month; each item searched online uses one)
- [DimasAgent](https://github.com/VictorAraujopy/DimasAgent) on the same machine, with quotes on: it creates the inbox folder and delivers the quotes

## Setup

```bash
uv sync
cp .env.example .env
```

Fill in `.env`:

| Variable | Meaning |
|---|---|
| `OPENROUTER_API_KEY` | OpenRouter API key |
| `EXTRACTION_LLM_MODELS` | models that read the email, in order of use, comma-separated; the next one is used only if the previous one fails |
| `MATCHING_LLM_MODELS` | models that pick the store products and the online listings for the requested items, in the same format |
| `GMAIL_USER` | the store's email address |
| `GMAIL_APP_PASSWORD` | Gmail app password |
| `POLL_INTERVAL_MINUTES` | time between inbox checks |
| `PROCESS_EMAILS_SINCE` | date (YYYY-MM-DD) from which emails are processed; older ones are never touched |
| `BLING_CLIENT_ID` | client id of the Bling app |
| `BLING_CLIENT_SECRET` | client secret of the Bling app |
| `SERPAPI_API_KEY` | SerpApi API key |
| `ONLINE_MARKUP_PERCENT` | percent added over the cheapest online cost: 30 sells a R$ 100 item at R$ 130 |
| `QUOTE_INBOX_DIR` | Dimas's inbox folder for finished quotes (`data/quote_inbox/` inside DimasAgent), relative to this project's root |

Then authorize the Bling app once:

```bash
uv run python scripts/bling_authorize.py
```

It opens the Bling consent page in the browser and listens on `127.0.0.1:8765` for the answer. The tokens are saved to `data/bling/bling_tokens.json` and renewed by the agent from then on. Run it again only if the agent reports that the authorization was lost.

## Commands

```bash
uv run pytest                                                   # automated tests, no network
uv run python scripts/evaluate_extraction.py                    # evaluates the extraction against the real LLM
uv run python scripts/evaluate_matching.py                      # evaluates the catalog search against the real catalog and LLM
uv run python scripts/search_bling.py                           # runs the catalog search for the items of every answer key
uv run python scripts/evaluate_picking.py                      # evaluates the online listing picking against saved search results and the real LLM
uv run python scripts/run_pipeline.py data/emails/<email>.eml   # runs every stage built so far on one saved email
```

The evaluations take `--model <OpenRouter model id>` and `--rounds <n>`. The extraction evaluation always runs the invented cases written in the script itself: a supplier quote, a quote approval and prompt injection attempts. Everything that uses real data (`data/emails/`, answer keys in `data/expected/`, `data/expected_matches/` and `data/expected_picks/`) only runs when that data exists on the machine, since it is not versioned. The picking evaluation searches SerpApi only once per email and saves the listings under `data/online_offers/`, so later rounds and models judge the same listings. `run_pipeline.py` sets no label: it prints each stage, saves the result under `data/pipeline_runs/` and hands the quote to Dimas through `QUOTE_INBOX_DIR`, so a running Dimas with quotes on sends it to the owner's chat; each item left for the internet uses one SerpApi search.

## Structure

```
src/budgetagent/
  settings.py      configuration read from the environment
  inbox/           Gmail (IMAP), filter, email parsing, PDF → text, clean text
  llm/             OpenRouter client
  extraction/      request schema, LLM extraction, grounding check
  sourcing/        Bling tokens, catalog reading, product matching with the LLM, store catalog search,
                   SerpApi (Google Shopping) client, online listing picking with the LLM, online search,
                   quote schema (the contract with Dimas) and quote building
  handoff/         the handoff to Dimas: its schema, building it, writing it into Dimas's inbox folder
scripts/           Bling authorization, evaluations, runs on real data
tests/             automated tests with invented data
```

## License

Copyright (c) 2026 VictorAraujopy. All rights reserved. No license is granted to use, copy, modify or distribute this code; see [LICENSE](LICENSE).
