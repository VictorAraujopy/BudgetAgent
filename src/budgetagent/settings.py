"""Configuration of the agent, read from the environment.

Locally the values come from the .env file; in Docker, from the compose file.
A missing or invalid value stops the agent at startup with the variable's name.
"""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

DOTENV_PATH = ".env"


class Settings(BaseModel):
    """Every value the agent needs from outside the code."""

    # The environment holds many unrelated variables (PATH, HOME...): ignore them.
    model_config = ConfigDict(extra="ignore", frozen=True)

    openrouter_api_key: SecretStr = Field(alias="OPENROUTER_API_KEY", min_length=1)
    # One model list per LLM step, each tried in order: reading the email is easy, picking products is not.
    # The matching models judge both the store catalog and the online listings: the same task.
    extraction_llm_models: list[str] = Field(alias="EXTRACTION_LLM_MODELS", min_length=1)
    matching_llm_models: list[str] = Field(alias="MATCHING_LLM_MODELS", min_length=1)
    gmail_user: str = Field(alias="GMAIL_USER", min_length=1)
    gmail_app_password: SecretStr = Field(alias="GMAIL_APP_PASSWORD", min_length=1)
    poll_interval_minutes: int = Field(alias="POLL_INTERVAL_MINUTES", gt=0)
    process_emails_since: date = Field(alias="PROCESS_EMAILS_SINCE")
    bling_client_id: str = Field(alias="BLING_CLIENT_ID", min_length=1)
    bling_client_secret: SecretStr = Field(alias="BLING_CLIENT_SECRET", min_length=1)
    serpapi_api_key: SecretStr = Field(alias="SERPAPI_API_KEY", min_length=1)
    # Online items are sold at their cheapest cost plus this percent; Bling items keep the store's own price.
    online_markup_percent: Decimal = Field(alias="ONLINE_MARKUP_PERCENT", ge=0)
    # Dimas's folder where each finished quote is dropped as a JSON file (see handoff/dimas_inbox.py).
    quote_inbox_dir: Path = Field(alias="QUOTE_INBOX_DIR")

    @field_validator("extraction_llm_models", "matching_llm_models", mode="before")
    @classmethod
    def split_model_list(cls, comma_separated_models: str) -> list[str]:
        """Turn "model-a,model-b" into ["model-a", "model-b"], skipping blanks."""
        model_names = [model_name.strip() for model_name in comma_separated_models.split(",")]
        return [model_name for model_name in model_names if model_name]


def load_settings() -> Settings:
    """Load the .env file when there is one, then validate the environment into Settings."""
    load_dotenv(DOTENV_PATH)
    return Settings.model_validate(dict(os.environ))
