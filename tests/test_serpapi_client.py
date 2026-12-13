"""Tests for the Google Shopping search through SerpApi, with the API replaced by invented listings."""

from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from budgetagent.sourcing import serpapi_client
from budgetagent.sourcing.offer_schema import OnlineOffer
from budgetagent.sourcing.serpapi_client import SerpApiRequestError, search_offers

API_KEY = SecretStr("test-serpapi-key-123")


class FakeSerpApi:
    """Stands in for httpx.get: answers with a prepared response, or raises a prepared error, and keeps every request."""

    def __init__(self, answer: httpx.Response | Exception) -> None:
        self.answer = answer
        self.requests: list[tuple[str, dict]] = []

    def get(self, url: str, params: dict, timeout: float) -> httpx.Response:
        """Record the request and return the prepared answer."""
        self.requests.append((url, params))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def raw_result(title: str, price: float | None, store: str | None = "Loja Exemplo", **extra_fields: object) -> dict:
    """Return a listing with the fields SerpApi's Google Shopping results send."""
    result = {
        "position": 1,
        "title": title,
        "product_link": f"https://www.google.com.br/search?ibp=oshop&q={title}",
        "price": f"R$ {price}",
        "extracted_price": price,
        "rating": 4.5,
        **extra_fields,
    }
    if store is not None:
        result["source"] = store
    return result


def shopping_answer(results: list[dict]) -> httpx.Response:
    """Return SerpApi's answer to a search with these results."""
    return httpx.Response(200, json={"search_metadata": {"status": "Success"}, "shopping_results": results})


def refuse_writes(*args: object, **kwargs: object) -> None:
    """Fail the test: the search only reads."""
    raise AssertionError("only GET may be sent to SerpApi")


def use_fake_api(monkeypatch: pytest.MonkeyPatch, answer: httpx.Response | Exception) -> FakeSerpApi:
    """Send this test's GETs to a fake SerpApi, and fail on any other method."""
    fake_api = FakeSerpApi(answer)
    monkeypatch.setattr(serpapi_client.httpx, "get", fake_api.get)
    for write_method in ("post", "put", "patch", "delete"):
        monkeypatch.setattr(serpapi_client.httpx, write_method, refuse_writes)
    return fake_api


def test_search_asks_google_shopping_in_brazil_for_the_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """Brazilian Google Shopping, the query as given and the key."""
    fake_api = use_fake_api(monkeypatch, shopping_answer([]))

    search_offers(API_KEY, "fita isolante 20m")

    [(url, params)] = fake_api.requests
    assert url == "https://serpapi.com/search.json"
    assert params == {
        "engine": "google_shopping",
        "gl": "br",
        "hl": "pt-br",
        "google_domain": "google.com.br",
        "location": "Brazil",
        "q": "fita isolante 20m",
        "api_key": "test-serpapi-key-123",
    }


def test_listings_keep_google_order_and_their_exact_price(monkeypatch: pytest.MonkeyPatch) -> None:
    """The price keeps its exact value, and a listing without a store is kept."""
    first = raw_result("Fita isolante 20 m preta", 12.9)
    second = raw_result("Fita isolante 10 m", 4.5, store=None)
    use_fake_api(monkeypatch, shopping_answer([first, second]))

    offers = search_offers(API_KEY, "fita isolante")

    assert offers == [
        OnlineOffer(title="Fita isolante 20 m preta", store="Loja Exemplo", price=Decimal("12.9"), link=first["product_link"]),
        OnlineOffer(title="Fita isolante 10 m", store=None, price=Decimal("4.5"), link=second["product_link"]),
    ]


def test_used_listings_without_price_and_repeats_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A second-hand listing, one with no price and an exact repeat are left out."""
    kept = raw_result("Fita isolante 20 m preta", 12.9)
    use_fake_api(monkeypatch, shopping_answer([
        kept,
        raw_result("Fita isolante 20 m usada", 3.0, second_hand_condition="usado"),
        raw_result("Fita isolante caixa", None),
        dict(kept),
    ]))

    offers = search_offers(API_KEY, "fita isolante")

    assert [offer.title for offer in offers] == ["Fita isolante 20 m preta"]


def test_search_without_results_is_an_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """SerpApi answers 200 with an error message and no results: nothing found, not a failure."""
    use_fake_api(monkeypatch, httpx.Response(200, json={"error": "Google hasn't returned any results for this query."}))

    assert search_offers(API_KEY, "produto inexistente xyz") == []


def test_refused_search_raises_with_serpapi_message_and_without_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wrong key or an empty quota stops the search with SerpApi's own explanation."""
    use_fake_api(monkeypatch, httpx.Response(401, json={"error": "Invalid API key."}))

    with pytest.raises(SerpApiRequestError, match="401: Invalid API key") as raised:
        search_offers(API_KEY, "fita isolante")

    assert API_KEY.get_secret_value() not in str(raised.value)


def test_network_failure_raises_without_the_url_or_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The httpx error may carry the URL with the key, so it is neither in the message nor in the traceback."""
    url_with_key = f"https://serpapi.com/search.json?api_key={API_KEY.get_secret_value()}"
    use_fake_api(monkeypatch, httpx.ConnectError(f"failed to reach {url_with_key}"))

    with pytest.raises(SerpApiRequestError) as raised:
        search_offers(API_KEY, "fita isolante")

    assert API_KEY.get_secret_value() not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__
