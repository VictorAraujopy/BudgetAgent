"""Tests for reading the catalog from Bling, with the API replaced by invented products."""

from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from budgetagent.sourcing import bling_client
from budgetagent.sourcing.bling_client import BlingRequestError, fetch_catalog
from budgetagent.sourcing.catalog_schema import CatalogProduct

ACCESS_TOKEN = SecretStr("test-access")


class FakeBlingApi:
    """Stands in for httpx.get: answers like Bling's product list and keeps every request.

    Scripted failures (responses or exceptions) are handed out first, one per request.
    """

    def __init__(self, products: list[dict]) -> None:
        self.products = products
        self.scripted_failures: list[httpx.Response | Exception] = []
        self.requests: list[tuple[str, dict, dict]] = []

    def get(self, url: str, params: dict, headers: dict[str, str], timeout: float) -> httpx.Response:
        """Record the request and return the page of products it asks for."""
        self.requests.append((url, params, headers))
        if self.scripted_failures:
            failure = self.scripted_failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        first_index = (params["pagina"] - 1) * params["limite"]
        return httpx.Response(200, json={"data": self.products[first_index:first_index + params["limite"]]})

    def pages_requested(self) -> list[int]:
        """Return the page numbers asked for, in order."""
        return [params["pagina"] for _, params, _ in self.requests]


def raw_product(product_id: int, name: str, price: float) -> dict:
    """Return a product with every field Bling's list sends, stock included even though the catalog ignores it."""
    return {
        "id": product_id,
        "nome": name,
        "codigo": f"COD{product_id}",
        "preco": price,
        "precoCusto": 1.0,
        "estoque": {"saldoVirtualTotal": -3},
        "tipo": "P",
        "situacao": "A",
        "formato": "S",
        "descricaoCurta": "",
        "imagemURL": "",
    }


def refuse_writes(*args: object, **kwargs: object) -> None:
    """Fail the test: Bling is read only."""
    raise AssertionError("only GET may be sent to Bling")


@pytest.fixture
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace the pauses with a record of them, and fail on any request other than GET."""
    recorded_pauses: list[float] = []
    monkeypatch.setattr(bling_client.time, "sleep", recorded_pauses.append)
    for write_method in ("post", "put", "patch", "delete"):
        monkeypatch.setattr(bling_client.httpx, write_method, refuse_writes)
    return recorded_pauses


def use_fake_api(monkeypatch: pytest.MonkeyPatch, fake_api: FakeBlingApi) -> FakeBlingApi:
    """Send this test's GETs to the fake API."""
    monkeypatch.setattr(bling_client.httpx, "get", fake_api.get)
    return fake_api


def store_api() -> FakeBlingApi:
    """A small store, listed out of order and with mixed case, and one product without a price."""
    return FakeBlingApi([
        raw_product(11, "TINTA ESMALTE AZUL 3,6L", 89.5),
        raw_product(12, "disjuntor din 20A curva C", 12.9),
        raw_product(13, "BRINDE CANETA", 0.0),
        raw_product(14, "FITA ISOLANTE 20M", 6.0),
    ])


def test_catalog_has_the_priced_products_in_alphabetical_order(monkeypatch: pytest.MonkeyPatch, pauses: list[float]) -> None:
    """A zero price is dropped, the price keeps its exact value, and upper or lower case does not change the order."""
    use_fake_api(monkeypatch, store_api())

    catalog = fetch_catalog(ACCESS_TOKEN)

    assert catalog.products == [
        CatalogProduct(bling_id=12, name="disjuntor din 20A curva C", code="COD12", price=Decimal("12.9")),
        CatalogProduct(bling_id=14, name="FITA ISOLANTE 20M", code="COD14", price=Decimal("6.0")),
        CatalogProduct(bling_id=11, name="TINTA ESMALTE AZUL 3,6L", code="COD11", price=Decimal("89.5")),
    ]


def test_every_request_is_an_authenticated_get_for_active_products(monkeypatch: pytest.MonkeyPatch, pauses: list[float]) -> None:
    """The token and the JWT header go on every request, and the list is always filtered to active products."""
    fake_api = use_fake_api(monkeypatch, store_api())

    fetch_catalog(ACCESS_TOKEN)

    for url, params, headers in fake_api.requests:
        assert url == f"{bling_client.BLING_API_URL}/produtos"
        assert params["criterio"] == bling_client.ACTIVE_PRODUCTS
        assert headers == {"Authorization": "Bearer test-access", "enable-jwt": "1"}


def test_every_request_waits_before_going_out(monkeypatch: pytest.MonkeyPatch, pauses: list[float]) -> None:
    """One pause per request keeps the account under Bling's 3 requests per second."""
    fake_api = use_fake_api(monkeypatch, store_api())

    fetch_catalog(ACCESS_TOKEN)

    assert pauses == [bling_client.SECONDS_BETWEEN_REQUESTS] * len(fake_api.requests)


@pytest.mark.parametrize(("product_count", "expected_pages"), [(5, [1, 2, 3]), (4, [1, 2, 3]), (1, [1])])
def test_pages_are_read_until_a_short_page(
    monkeypatch: pytest.MonkeyPatch, pauses: list[float], product_count: int, expected_pages: list[int]
) -> None:
    """With 2 per page: 5 products take 3 pages, 4 need an empty third page to know they ended, 1 fits in one."""
    monkeypatch.setattr(bling_client, "PAGE_SIZE", 2)
    products = [raw_product(product_id, f"PRODUTO {product_id}", 1.0) for product_id in range(1, product_count + 1)]
    fake_api = use_fake_api(monkeypatch, FakeBlingApi(products))

    catalog = fetch_catalog(ACCESS_TOKEN)

    assert [product.bling_id for product in catalog.products] == list(range(1, product_count + 1))
    assert fake_api.pages_requested() == expected_pages


def test_a_rate_limited_request_is_tried_again(monkeypatch: pytest.MonkeyPatch, pauses: list[float]) -> None:
    """A 429 waits a little longer and repeats the same request, and the catalog still comes out whole."""
    fake_api = use_fake_api(monkeypatch, store_api())
    fake_api.scripted_failures = [httpx.Response(429, json={"error": {"type": "TOO_MANY_REQUESTS"}})]

    catalog = fetch_catalog(ACCESS_TOKEN)

    assert len(catalog.products) == 3
    assert fake_api.requests[0] == fake_api.requests[1]
    assert bling_client.SECONDS_AFTER_RATE_LIMIT in pauses


def test_a_limit_that_does_not_pass_becomes_a_request_error(monkeypatch: pytest.MonkeyPatch, pauses: list[float]) -> None:
    """After the last attempt, a 429 is a failed read: the email waits for the next cycle."""
    fake_api = use_fake_api(monkeypatch, store_api())
    rate_limited = httpx.Response(429, json={"error": {"type": "TOO_MANY_REQUESTS"}})
    fake_api.scripted_failures = [rate_limited] * bling_client.ATTEMPTS_WHEN_RATE_LIMITED

    with pytest.raises(BlingRequestError, match="429"):
        fetch_catalog(ACCESS_TOKEN)

    assert len(fake_api.requests) == bling_client.ATTEMPTS_WHEN_RATE_LIMITED


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(500, text="internal error"),
        httpx.Response(401, json={"error": {"type": "invalid_token"}}),
        httpx.ConnectError("connection refused"),
    ],
    ids=["bling down", "token refused", "network down"],
)
def test_a_failed_read_becomes_a_request_error(monkeypatch: pytest.MonkeyPatch, pauses: list[float], failure: httpx.Response | Exception) -> None:
    """Any failure to read is one error type, so the caller has one thing to handle."""
    fake_api = use_fake_api(monkeypatch, store_api())
    fake_api.scripted_failures = [failure]

    with pytest.raises(BlingRequestError):
        fetch_catalog(ACCESS_TOKEN)
