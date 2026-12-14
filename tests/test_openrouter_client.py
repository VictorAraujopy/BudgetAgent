"""Tests for asking OpenRouter for JSON, with the network replaced by scripted answers."""

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from budgetagent.llm import openrouter_client
from budgetagent.llm.openrouter_client import AllModelsFailedError, ask_for_json
from budgetagent.settings import Settings

FIRST_MODEL = "vendor/first-model"
SECOND_MODEL = "vendor/second-model"
MODELS = [FIRST_MODEL, SECOND_MODEL]


class FruitCount(BaseModel):
    """A tiny answer shape, so these tests do not depend on the quote schema."""

    model_config = ConfigDict(extra="forbid")

    fruit: str
    count: int


class ScriptedOpenRouter:
    """Stands in for httpx.post: hands out prepared answers in order and keeps every request body."""

    def __init__(self, scripted_answers: list[httpx.Response | Exception]) -> None:
        self.scripted_answers = list(scripted_answers)
        self.sent_bodies: list[dict] = []

    def post(self, url: str, headers: dict[str, str], json: dict, timeout: float) -> httpx.Response:
        """Record the request and return (or raise) the next scripted answer."""
        self.sent_bodies.append(json)
        next_answer = self.scripted_answers.pop(0)
        if isinstance(next_answer, Exception):
            raise next_answer
        return next_answer


def model_answer(content: str) -> httpx.Response:
    """Return an OpenRouter response whose answer text is the given content."""
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.fixture
def settings() -> Settings:
    """Settings with invented credentials; the models to try are passed on each call."""
    return Settings.model_validate({
        "OPENROUTER_API_KEY": "test-key",
        "EXTRACTION_LLM_MODELS": "vendor/extraction-model",
        "MATCHING_LLM_MODELS": "vendor/matching-model",
        "GMAIL_USER": "loja@exemplo.com.br",
        "GMAIL_APP_PASSWORD": "test-password",
        "POLL_INTERVAL_MINUTES": "10",
        "PROCESS_EMAILS_SINCE": "2026-12-11",
        "BLING_CLIENT_ID": "test-client-id",
        "BLING_CLIENT_SECRET": "test-client-secret",
        "SERPAPI_API_KEY": "test-serpapi-key",
        "ONLINE_MARKUP_PERCENT": "30",
        "QUOTE_INBOX_DIR": "data/quote_inbox",
    })


def script_openrouter(monkeypatch: pytest.MonkeyPatch, scripted_answers: list[httpx.Response | Exception]) -> ScriptedOpenRouter:
    """Replace the network with the scripted answers for one test."""
    scripted_openrouter = ScriptedOpenRouter(scripted_answers)
    monkeypatch.setattr(openrouter_client.httpx, "post", scripted_openrouter.post)
    return scripted_openrouter


def test_valid_answer_from_the_first_model_is_returned(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """One request, to the first model, with the privacy requirements and the schema in the system prompt."""
    openrouter = script_openrouter(monkeypatch, [model_answer('{"fruit": "maçã", "count": 3}')])

    answer = ask_for_json(settings, MODELS, "Count the fruit.", "três maçãs", FruitCount)

    assert answer == FruitCount(fruit="maçã", count=3)
    sent_body = openrouter.sent_bodies[0]
    assert sent_body["model"] == FIRST_MODEL
    assert sent_body["provider"] == {"zdr": True, "quantizations": ["bf16", "fp8"]}
    assert '"count"' in sent_body["messages"][0]["content"]
    assert sent_body["messages"][1]["content"] == "três maçãs"


def test_answer_inside_a_code_fence_is_accepted(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """Models often wrap the JSON in ```json fences or add a sentence; only the object matters."""
    script_openrouter(monkeypatch, [model_answer('Aqui está:\n```json\n{"fruit": "pera", "count": 1}\n```')])

    assert ask_for_json(settings, MODELS, "Count the fruit.", "uma pera", FruitCount).count == 1


def test_invalid_answer_gets_one_fix_with_the_errors(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """The second request carries the bad answer and names the field that broke."""
    openrouter = script_openrouter(monkeypatch, [
        model_answer('{"fruit": "uva", "count": "muitas"}'),
        model_answer('{"fruit": "uva", "count": 12}'),
    ])

    answer = ask_for_json(settings, MODELS, "Count the fruit.", "uma dúzia de uvas", FruitCount)

    assert answer.count == 12
    fix_messages = openrouter.sent_bodies[1]["messages"]
    assert fix_messages[2] == {"role": "assistant", "content": '{"fruit": "uva", "count": "muitas"}'}
    assert "- count:" in fix_messages[3]["content"]
    assert openrouter.sent_bodies[1]["model"] == FIRST_MODEL


def test_model_that_stays_invalid_hands_over_to_the_next(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """Two broken answers from one model move on to the next model."""
    openrouter = script_openrouter(monkeypatch, [
        model_answer("não sei"),
        model_answer("continuo sem saber"),
        model_answer('{"fruit": "kiwi", "count": 2}'),
    ])

    answer = ask_for_json(settings, MODELS, "Count the fruit.", "dois kiwis", FruitCount)

    assert answer.fruit == "kiwi"
    assert [body["model"] for body in openrouter.sent_bodies] == [FIRST_MODEL, FIRST_MODEL, SECOND_MODEL]


@pytest.mark.parametrize("failed_request", [
    httpx.Response(500, text="upstream error"),
    httpx.Response(429, text="rate limited"),
    httpx.Response(200, json={"error": {"message": "provider failed"}}),
    httpx.ReadTimeout("timed out"),
    httpx.ConnectError("no network"),
])
def test_request_failure_moves_to_the_next_model(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, failed_request: httpx.Response | Exception
) -> None:
    """HTTP errors, errors inside a 200, timeouts and network failures all skip to the next model."""
    openrouter = script_openrouter(monkeypatch, [failed_request, model_answer('{"fruit": "lima", "count": 4}')])

    answer = ask_for_json(settings, MODELS, "Count the fruit.", "quatro limas", FruitCount)

    assert answer.count == 4
    assert [body["model"] for body in openrouter.sent_bodies] == [FIRST_MODEL, SECOND_MODEL]


def test_all_models_failing_raises(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    """When no model gives a valid answer the caller is told, so the email can be retried later."""
    script_openrouter(monkeypatch, [httpx.Response(503), httpx.ConnectError("no network")])

    with pytest.raises(AllModelsFailedError):
        ask_for_json(settings, MODELS, "Count the fruit.", "nada", FruitCount)
