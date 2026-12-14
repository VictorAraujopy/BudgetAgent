"""Tests for the Bling tokens, with the token endpoint replaced by scripted answers."""

import json
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from budgetagent.settings import Settings
from budgetagent.sourcing import bling_auth
from budgetagent.sourcing.bling_auth import (
    BlingAuthorizationLostError,
    BlingTokenRequestError,
    BlingTokens,
    build_authorization_url,
    ensure_fresh_tokens,
    exchange_authorization_code,
    load_tokens,
    save_tokens,
)

SIX_HOURS_IN_SECONDS = 21600
# The body Bling really sends when a refresh token is no longer valid.
INVALID_GRANT_BODY = {"error": {"type": "invalid_grant", "message": "invalid_grant", "description": "Invalid refresh token"}}
INVALID_CLIENT_BODY = {"error": {"type": "invalid_client", "message": "invalid_client", "description": "Invalid client"}}


class ScriptedTokenEndpoint:
    """Stands in for httpx.post: hands out prepared answers in order and keeps every request."""

    def __init__(self, scripted_answers: list[httpx.Response | Exception]) -> None:
        self.scripted_answers = list(scripted_answers)
        self.sent_forms: list[dict[str, str]] = []
        self.sent_auth: list[tuple[str, str]] = []
        self.sent_headers: list[dict[str, str]] = []

    def post(self, url: str, data: dict[str, str], auth: tuple[str, str], headers: dict[str, str], timeout: float) -> httpx.Response:
        """Record the request and return (or raise) the next scripted answer."""
        self.sent_forms.append(data)
        self.sent_auth.append(auth)
        self.sent_headers.append(headers)
        next_answer = self.scripted_answers.pop(0)
        if isinstance(next_answer, Exception):
            raise next_answer
        return next_answer


def token_answer(access_token: str, refresh_token: str) -> httpx.Response:
    """Return a token endpoint answer like Bling's, with a six-hour access token."""
    answer = {"access_token": access_token, "refresh_token": refresh_token, "expires_in": SIX_HOURS_IN_SECONDS, "token_type": "Bearer"}
    return httpx.Response(200, json=answer)


def tokens_expiring_in(time_left: timedelta) -> BlingTokens:
    """Return invented tokens whose access token stops working after the given time."""
    return BlingTokens(access_token="old-access", refresh_token="old-refresh", access_token_expires_at=datetime.now(UTC) + time_left)


def script_token_endpoint(monkeypatch: pytest.MonkeyPatch, scripted_answers: list[httpx.Response | Exception]) -> ScriptedTokenEndpoint:
    """Replace the network with the scripted answers for one test."""
    scripted_endpoint = ScriptedTokenEndpoint(scripted_answers)
    monkeypatch.setattr(bling_auth.httpx, "post", scripted_endpoint.post)
    return scripted_endpoint


@pytest.fixture
def settings() -> Settings:
    """Settings with invented credentials."""
    return Settings.model_validate({
        "OPENROUTER_API_KEY": "test-key",
        "EXTRACTION_LLM_MODELS": "vendor/model",
        "MATCHING_LLM_MODELS": "vendor/model",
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


@pytest.fixture
def token_file(tmp_path: Path) -> Path:
    """A token file inside the test's own folder, never the real one."""
    return tmp_path / "bling_tokens.json"


def test_authorization_url_asks_for_a_code_for_this_app_with_the_given_state(settings: Settings) -> None:
    authorization_url = urlparse(build_authorization_url(settings, "random-state"))

    query = parse_qs(authorization_url.query)
    assert authorization_url.netloc == "www.bling.com.br"
    assert query == {"response_type": ["code"], "client_id": ["test-client-id"], "state": ["random-state"]}


def test_code_exchange_sends_the_code_as_the_app_and_asks_for_jwt(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    scripted_endpoint = script_token_endpoint(monkeypatch, [token_answer("first-access", "first-refresh")])

    tokens = exchange_authorization_code(settings, "one-time-code")

    assert scripted_endpoint.sent_forms == [{"grant_type": "authorization_code", "code": "one-time-code"}]
    assert scripted_endpoint.sent_auth == [("test-client-id", "test-client-secret")]
    assert scripted_endpoint.sent_headers[0]["enable-jwt"] == "1"
    assert tokens.access_token.get_secret_value() == "first-access"
    assert tokens.refresh_token.get_secret_value() == "first-refresh"


def test_expiry_time_comes_from_the_lifetime_in_seconds(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    script_token_endpoint(monkeypatch, [token_answer("first-access", "first-refresh")])

    tokens = exchange_authorization_code(settings, "one-time-code")

    expected_expiry = datetime.now(UTC) + timedelta(seconds=SIX_HOURS_IN_SECONDS)
    assert abs(tokens.access_token_expires_at - expected_expiry) < timedelta(seconds=5)


def test_tokens_far_from_expiry_are_used_without_asking_bling(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, token_file: Path
) -> None:
    save_tokens(tokens_expiring_in(timedelta(hours=2)), token_file)
    scripted_endpoint = script_token_endpoint(monkeypatch, [])

    tokens = ensure_fresh_tokens(settings, token_file)

    assert scripted_endpoint.sent_forms == []
    assert tokens.access_token.get_secret_value() == "old-access"


def test_tokens_close_to_expiry_are_renewed_and_saved(monkeypatch: pytest.MonkeyPatch, settings: Settings, token_file: Path) -> None:
    save_tokens(tokens_expiring_in(timedelta(minutes=10)), token_file)
    scripted_endpoint = script_token_endpoint(monkeypatch, [token_answer("new-access", "new-refresh")])

    tokens = ensure_fresh_tokens(settings, token_file)

    assert scripted_endpoint.sent_forms == [{"grant_type": "refresh_token", "refresh_token": "old-refresh"}]
    assert tokens.access_token.get_secret_value() == "new-access"
    assert load_tokens(token_file).refresh_token.get_secret_value() == "new-refresh"


def test_rejected_refresh_token_means_the_authorization_was_lost(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, token_file: Path
) -> None:
    save_tokens(tokens_expiring_in(timedelta(minutes=10)), token_file)
    script_token_endpoint(monkeypatch, [httpx.Response(400, json=INVALID_GRANT_BODY)])

    with pytest.raises(BlingAuthorizationLostError):
        ensure_fresh_tokens(settings, token_file)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503, text="Service Unavailable"),
        httpx.Response(401, json=INVALID_CLIENT_BODY),
        httpx.ConnectError("no route to host"),
    ],
)
def test_other_failures_are_not_a_lost_authorization_and_keep_the_saved_tokens(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, token_file: Path, failure: httpx.Response | Exception
) -> None:
    save_tokens(tokens_expiring_in(timedelta(minutes=10)), token_file)
    script_token_endpoint(monkeypatch, [failure])

    with pytest.raises(BlingTokenRequestError) as raised:
        ensure_fresh_tokens(settings, token_file)

    assert not isinstance(raised.value, BlingAuthorizationLostError)
    assert load_tokens(token_file).refresh_token.get_secret_value() == "old-refresh"


def test_missing_token_file_means_the_authorization_was_lost(settings: Settings, token_file: Path) -> None:
    with pytest.raises(BlingAuthorizationLostError, match="bling_authorize.py"):
        ensure_fresh_tokens(settings, token_file)


def test_saved_tokens_read_back_the_same_and_only_the_owner_can_read_them(tmp_path: Path, token_file: Path) -> None:
    original_tokens = tokens_expiring_in(timedelta(hours=6))

    save_tokens(original_tokens, token_file)

    assert load_tokens(token_file) == original_tokens
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    assert [path.name for path in tmp_path.iterdir()] == [token_file.name]


def test_a_save_that_fails_halfway_leaves_the_old_tokens_intact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, token_file: Path
) -> None:
    save_tokens(tokens_expiring_in(timedelta(hours=1)), token_file)
    old_file_content = token_file.read_text()

    def crash_before_the_rename(source: str, target: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(bling_auth.os, "replace", crash_before_the_rename)
    with pytest.raises(OSError):
        save_tokens(tokens_expiring_in(timedelta(hours=6)), token_file)

    assert token_file.read_text() == old_file_content
    assert json.loads(old_file_content)["refresh_token"] == "old-refresh"
    assert [path.name for path in tmp_path.iterdir()] == [token_file.name]
