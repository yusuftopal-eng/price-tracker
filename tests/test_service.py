import asyncio
from collections.abc import Callable
from decimal import Decimal

import httpx
import pytest

from pricewatch.fetch import Fetcher, FetchError
from pricewatch.notify import Alert, from_env
from pricewatch.service import Checker
from pricewatch.store import Store

from .conftest import Shop

URL = "https://shop.test/p/1"


class Recorder:
    def __init__(self) -> None:
        self.alerts: list[Alert] = []

    def send(self, alert: Alert) -> None:
        self.alerts.append(alert)


class Broken:
    def send(self, alert: Alert) -> None:
        raise RuntimeError("smtp down")


def fetcher(make_client: Callable[[], httpx.AsyncClient]) -> Fetcher:
    return Fetcher(make_client(), per_host_delay=0, retries=2)


def test_fetcher_retries_respects_robots_and_reports_errors(
    shop: Shop, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    shop.routes["/ok"] = (200, "hello")
    shop.routes["/gone"] = (404, "")
    shop.routes["/busy"] = (503, "")
    shop.robots = "User-agent: *\nDisallow: /private\n"

    async def run() -> None:
        f = Fetcher(make_client(), per_host_delay=0, retries=1)
        assert await f.get("https://shop.test/ok") == "hello"
        with pytest.raises(FetchError, match="404"):
            await f.get("https://shop.test/gone")
        with pytest.raises(FetchError, match="503"):
            await f.get("https://shop.test/busy")
        with pytest.raises(FetchError, match="robots"):
            await f.get("https://shop.test/private/x")
        await f.aclose()

    asyncio.run(run())
    assert shop.hits["/busy"] == 2  # one retry
    assert shop.hits["/robots.txt"] == 1  # cached per origin
    assert "/private/x" not in shop.hits


def test_alerts_fire_on_transitions_only(shop: Shop, make_client: Callable[[], httpx.AsyncClient]) -> None:
    store = Store(":memory:")
    product = store.add(URL, target=Decimal("1000"))
    rec = Recorder()
    checker = Checker(store, fetcher(make_client), [Broken(), rec])

    def check(price: str, stock: str = "InStock") -> list[str]:
        shop.product("/p/1", price, stock)
        result = asyncio.run(checker.check(store.get(product.id) or product))
        assert result.error is None
        return [a.message for a in result.alerts]

    assert check("1200") == []  # first reading: nothing to compare with
    assert store.get(product.id).title == "Kulaklık"  # type: ignore[union-attr]
    assert check("1100")[0].startswith("Şimdiye kadarki en düşük")
    assert check("1150") == []
    assert check("999,90")[0].startswith("Fiyat hedefinizin altına indi: 999,90 ₺")
    assert check("950")[0].startswith("Şimdiye kadarki en düşük")  # dropping further is still worth knowing
    assert check("950") == []  # unchanged: no repeat
    assert check("1050") == []
    assert check("990", "OutOfStock")[0].startswith("Fiyat hedefinizin altına indi")
    assert "Tekrar stokta" in check("990")[0]
    assert len(rec.alerts) == 5  # the broken notifier did not stop the working one


def test_errors_are_recorded_and_do_not_reset_history(shop: Shop, make_client: Callable[[], httpx.AsyncClient]) -> None:
    store = Store(":memory:")
    p = store.add(URL)
    checker = Checker(store, fetcher(make_client))
    shop.product("/p/1", "500")
    asyncio.run(checker.check(p))
    shop.routes["/p/1"] = (200, "<html>no price here</html>")
    result = asyncio.run(checker.check(p))
    assert result.error and "structured" in result.error
    shop.product("/p/1", "450")
    result = asyncio.run(checker.check(p))
    assert result.previous == Decimal("500.00") and result.change_percent == -10.0
    assert [c.error is not None for c in store.history(p.id)] == [False, True, False]
    assert store.lowest(p.id) == Decimal("450.00")


def test_check_all_runs_every_product(shop: Shop, make_client: Callable[[], httpx.AsyncClient]) -> None:
    store = Store(":memory:")
    for i in range(1, 4):
        store.add(f"https://shop.test/p/{i}")
        shop.product(f"/p/{i}", str(i * 100))
    results = asyncio.run(Checker(store, fetcher(make_client)).check_all())
    assert [r.price for r in results] == [Decimal("100.00"), Decimal("200.00"), Decimal("300.00")]


def test_notifiers_from_env() -> None:
    assert from_env({}) == []
    kinds = [
        type(n).__name__
        for n in from_env(
            {"PRICEWATCH_WEBHOOK_URL": "https://x", "PRICEWATCH_SMTP_HOST": "smtp", "PRICEWATCH_EMAIL_TO": "a@b.c"}
        )
    ]
    assert kinds == ["WebhookNotifier", "EmailNotifier"]
