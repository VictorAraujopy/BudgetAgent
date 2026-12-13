"""How much the OpenRouter key has spent so far, for the evaluation scripts to measure a run."""

import httpx

from budgetagent.settings import Settings

OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"


def openrouter_usage(settings: Settings) -> float:
    """Return how many dollars the OpenRouter key has spent so far (the count lags a few seconds behind)."""
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"}
    response = httpx.get(OPENROUTER_KEY_URL, headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()["data"]["usage"]
