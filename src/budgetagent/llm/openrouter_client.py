"""Ask an LLM on OpenRouter for a JSON answer with a given shape.

The models the caller names are tried in order. Every request demands a provider
that keeps no data and runs the model at full or near-full precision. The
answer is checked against a Pydantic class: a broken answer gets one chance to
be fixed, then the next model is tried. This module knows nothing about
quotes: callers bring the models, the instructions and the shape.
"""

import json
import logging

import httpx
from pydantic import BaseModel, ValidationError

from budgetagent.settings import Settings

LOGGER = logging.getLogger(__name__)

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
# The slowest answer in the model tests took 58 s.
REQUEST_TIMEOUT_SECONDS = 120
# zdr: only providers that store nothing. Quantizations: never below fp8, which loses accuracy.
PROVIDER_REQUIREMENTS = {"zdr": True, "quantizations": ["bf16", "fp8"]}
ATTEMPTS_PER_MODEL = 2
JSON_ONLY_INSTRUCTION = "Answer with ONLY a JSON object that follows this JSON Schema, with no text around it:"
ERROR_BODY_PREVIEW_LENGTH = 300


class AllModelsFailedError(RuntimeError):
    """None of the configured models gave a valid answer."""


class ModelRequestError(RuntimeError):
    """One request to one model did not come back with an answer."""


def ask_for_json[Shape: BaseModel](
    settings: Settings, models: list[str], instructions: str, user_text: str, answer_shape: type[Shape]
) -> Shape:
    """Return the first valid answer from the given models, tried in order."""
    answer_schema = json.dumps(answer_shape.model_json_schema(), ensure_ascii=False)
    system_prompt = f"{instructions}\n\n{JSON_ONLY_INSTRUCTION}\n{answer_schema}"
    for model in models:
        answer = ask_one_model(settings, model, system_prompt, user_text, answer_shape)
        if answer is not None:
            return answer
    raise AllModelsFailedError(f"no valid answer from any of the models {models}")


def ask_one_model[Shape: BaseModel](
    settings: Settings, model: str, system_prompt: str, user_text: str, answer_shape: type[Shape]
) -> Shape | None:
    """Ask one model, letting it fix an invalid answer once; None when it still fails."""
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}]
    for attempt_number in range(1, ATTEMPTS_PER_MODEL + 1):
        try:
            answer_text = chat_completion(settings, model, messages)
        except ModelRequestError as request_error:
            LOGGER.warning("model %s did not answer: %s", model, request_error)
            return None
        try:
            return answer_shape.model_validate_json(json_part_of(answer_text))
        except ValidationError as validation_error:
            LOGGER.warning("model %s, attempt %d: answer has %d errors", model, attempt_number, validation_error.error_count())
            messages = messages + [
                {"role": "assistant", "content": answer_text},
                {"role": "user", "content": fix_request(validation_error)},
            ]
    return None


def chat_completion(settings: Settings, model: str, messages: list[dict[str, str]]) -> str:
    """Send one chat request to OpenRouter and return the text of the answer."""
    api_key = settings.openrouter_api_key.get_secret_value()
    try:
        response = httpx.post(
            OPENROUTER_CHAT_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "messages": messages, "provider": PROVIDER_REQUIREMENTS},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as connection_error:
        raise ModelRequestError(f"{type(connection_error).__name__}: {connection_error}") from connection_error
    if response.is_error:
        raise ModelRequestError(f"HTTP {response.status_code}: {response.text[:ERROR_BODY_PREVIEW_LENGTH]}")
    return answer_text_of(response)


def answer_text_of(response: httpx.Response) -> str:
    """Pull the model's text out of an OpenRouter response."""
    try:
        response_body = response.json()
    except ValueError as decode_error:
        raise ModelRequestError("the response is not JSON") from decode_error
    # OpenRouter can return status 200 with an error inside, when the provider fails midway.
    choices = response_body.get("choices")
    if not choices:
        raise ModelRequestError(f"no answer in the response: {response_body.get('error')}")
    return choices[0]["message"].get("content") or ""


def json_part_of(answer_text: str) -> str:
    """Cut the JSON object out of the answer, dropping any text or code fence around it."""
    return answer_text[answer_text.find("{"): answer_text.rfind("}") + 1]


def fix_request(validation_error: ValidationError) -> str:
    """Tell the model what is wrong with its answer, one line per problem."""
    problem_lines = [
        f"- {'.'.join(str(part) for part in error['loc']) or 'answer'}: {error['msg']}"
        for error in validation_error.errors()
    ]
    return "Your answer does not follow the schema:\n" + "\n".join(problem_lines) + "\nAnswer again with ONLY the corrected JSON object."
