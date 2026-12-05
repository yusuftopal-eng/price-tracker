"""Checks products, records results and decides when a change is worth a notification."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from decimal import Decimal

from .extract import PriceNotFound, extract
from .fetch import Fetcher, FetchError
from .money import format_price
from .notify import Alert, Notifier
from .store import Product, Store

log = logging.getLogger(__name__)


@dataclass
class CheckResult:
    product: Product
    price: Decimal | None = None
    previous: Decimal | None = None
    in_stock: bool | None = None
    error: str | None = None
    alerts: list[Alert] = field(default_factory=list)

    @property
    def change_percent(self) -> float | None:
        if self.price is None or not self.previous:
            return None
        return round(float((self.price - self.previous) / self.previous * 100), 2)


def decide_alerts(
    product: Product,
    price: Decimal,
    in_stock: bool | None,
    previous: Decimal | None,
    previous_stock: bool | None,
    lowest_before: Decimal | None,
) -> list[Alert]:
    """
    Notify on transitions only, so a price sitting below the target does not alert on every check:
    crossing the target, a new all-time low, or coming back in stock.
    """
    name = product.title or product.url
    cur = product.currency
    alerts: list[Alert] = []
    if product.target is not None and price <= product.target and (previous is None or previous > product.target):
        alerts.append(
            Alert(
                name,
                product.url,
                f"Fiyat hedefinizin altına indi: {format_price(price, cur)} "
                f"(hedef {format_price(product.target, cur)})",
            )
        )
    elif lowest_before is not None and price < lowest_before:
        alerts.append(
            Alert(
                name,
                product.url,
                f"Şimdiye kadarki en düşük fiyat: {format_price(price, cur)} "
                f"(önceki en düşük {format_price(lowest_before, cur)})",
            )
        )
    if previous_stock is False and in_stock:
        alerts.append(Alert(name, product.url, f"Tekrar stokta: {format_price(price, cur)}"))
    return alerts


class Checker:
    def __init__(self, store: Store, fetcher: Fetcher, notifiers: list[Notifier] | None = None) -> None:
        self.store = store
        self.fetcher = fetcher
        self.notifiers = notifiers or []

    async def check(self, product: Product) -> CheckResult:
        result = CheckResult(product)
        last = self.store.last_good(product.id)
        lowest = self.store.lowest(product.id)
        result.previous = last.price if last else None
        try:
            html = await self.fetcher.get(product.url)
            data = extract(html, product.selector)
        except (FetchError, PriceNotFound) as e:
            result.error = str(e)
            self.store.record(product.id, None, None, result.error)
            return result

        result.price, result.in_stock = data.price, data.in_stock
        if product.title is None or product.currency is None:
            self.store.update(product.id, title=product.title or data.title, currency=product.currency or data.currency)
            product = self.store.get(product.id) or product
            result.product = product
        self.store.record(product.id, data.price, data.in_stock)
        result.alerts = decide_alerts(
            product, data.price, data.in_stock, result.previous, last.in_stock if last else None, lowest
        )
        for alert in result.alerts:
            for n in self.notifiers:
                try:
                    n.send(alert)
                except Exception as e:  # a broken notifier must not stop the other checks
                    log.warning("notification failed: %s", e)
        return result

    async def check_all(self, products: list[Product] | None = None) -> list[CheckResult]:
        products = self.store.all() if products is None else products
        # Different shops run in parallel; the fetcher serialises requests to the same shop.
        return list(await asyncio.gather(*(self.check(p) for p in products)))
