from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

PAGES = Path(__file__).parent / "pages"


class Shop:
    """In-memory shop for httpx.MockTransport: path → (status, body). Counts requests per path."""

    def __init__(self) -> None:
        self.routes: dict[str, tuple[int, str]] = {}
        self.hits: dict[str, int] = {}
        self.robots = ""

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.hits[path] = self.hits.get(path, 0) + 1
        if path == "/robots.txt":
            return httpx.Response(200, text=self.robots) if self.robots else httpx.Response(404)
        status, body = self.routes.get(path, (404, "not found"))
        return httpx.Response(status, text=body)

    def product(self, path: str, price: str, stock: str = "InStock", name: str = "Kulaklık") -> None:
        self.routes[path] = (
            200,
            f"""<script type="application/ld+json">{{"@type":"Product","name":"{name}",
            "offers":{{"price":"{price}","priceCurrency":"TRY","availability":"https://schema.org/{stock}"}}}}</script>""",
        )


@pytest.fixture
def shop() -> Shop:
    return Shop()


@pytest.fixture
def make_client(shop: Shop) -> Callable[[], httpx.AsyncClient]:
    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(shop.handler), base_url="https://shop.test")
