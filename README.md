# BudgetAgent

An agent that reads the quote requests an electrical supply store receives by email, understands what the customer asked for and builds the quote, which is delivered on the platform the store selects.

## How it works

```
Gmail → filter → clean text → LLM → request (JSON) → grounding check → price search → quote → delivery
```

1. **Collection:** on every cycle the agent searches Gmail (IMAP) for emails with a quote keyword in the subject (`orçamento`, `cotação`, `proposta` and their variants), starting from a configured date. Access is read-only: nothing is moved or marked as read. The only change the agent makes is adding one of its own labels (`BudgetAgent/processado`, `BudgetAgent/ignorado` or `BudgetAgent/falhou`), which records what has already been handled.
2. **Filter:** based on the headers, emails that cannot be a new request are skipped: those sent by the store itself, newsletters, automated messages, replies and forwards.
3. **Clean text:** the email body is turned into markdown, keeping item tables, followed by the text of each attached PDF. Links lose their tracking parameters, and email addresses and phone numbers are masked before anything leaves the machine.
4. **Extraction:** an LLM (through OpenRouter) returns the request as JSON validated with Pydantic. It says whether this really is a customer asking for prices and lists the items (description, quantity, unit, reference link), the billing CNPJ and any notes.
5. **Grounding check:** the code checks that every description, link and CNPJ the LLM returned exists in the original email.
6. **Price search** *(in progress)*: the store's ERP stock (read-only) and, when the item is not there, the lowest price online. Prices never go through the LLM: the code builds the quote.
7. **Delivery** *(in progress)*: the quote is delivered on the selected platform.

## Status

| Stage | Status |
|---|---|
| Collection, filter and Gmail labels | done |
| Clean text (body + PDF attachments) | done |
| LLM extraction + grounding check | done |
| Price search | in progress |
| Quote building and delivery | in progress |
| Continuous loop and deployment | in progress |

## Privacy and security

- **Masked contact data:** customers' email addresses and phone numbers are replaced by placeholders before the text reaches the LLM.
- **No retention at the LLM:** every request demands a zero data retention (ZDR) provider running the model at bf16 or fp8. Only the models in the configured list are used.
- **Prompt injection defense:**
  - the email is fenced by a tag with a random code, new on every call;
  - the LLM has a field to report suspicious instructions;
  - the code checks the result against the original email.
- **Least access:** read-only on Gmail plus the agent's own labels; read-only on the ERP.
- **Secrets and real data stay out of git:** secrets live only in `.env`, and real customer emails only in `data/`. Tests use invented data.

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- A Gmail account with IMAP enabled and an app password
- An [OpenRouter](https://openrouter.ai) API key, ideally with a spending limit

## Setup

```bash
uv sync
cp .env.example .env
```

Fill in `.env`:

| Variable | Meaning |
|---|---|
| `OPENROUTER_API_KEY` | OpenRouter API key |
| `LLM_MODELS` | models in order of use, comma-separated; the next one is used only if the previous one fails |
| `GMAIL_USER` | the store's email address |
| `GMAIL_APP_PASSWORD` | Gmail app password |
| `POLL_INTERVAL_MINUTES` | time between inbox checks |
| `PROCESS_EMAILS_SINCE` | date (YYYY-MM-DD) from which emails are processed; older ones are never touched |

## Commands

```bash
uv run pytest                                     # automated tests, no network
uv run python scripts/evaluate_extraction.py      # evaluates the extraction against the real LLM
```

The evaluation takes `--model <OpenRouter model id>` and `--rounds <n>`. It always runs the invented cases written in the script itself: a supplier quote, a quote approval and prompt injection attempts. Real cases (`data/emails/`, with answer keys in `data/expected/`) only run when they exist on the machine, since they are not versioned.

## Structure

```
src/budgetagent/
  settings.py      configuration read from the environment
  inbox/           Gmail (IMAP), filter, email parsing, PDF → text, clean text
  llm/             OpenRouter client
  extraction/      request schema, LLM extraction, grounding check
scripts/           extraction evaluation
tests/             automated tests with invented data
```

## License

Copyright (c) 2026 VictorAraujopy. All rights reserved. No license is granted to use, copy, modify or distribute this code; see [LICENSE](LICENSE).
