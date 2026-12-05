"""Command line interface: pricewatch add | list | check | history | remove | watch | export."""

from __future__ import annotations

import asyncio
import csv
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import notify
from .fetch import Fetcher
from .money import format_price, parse_price
from .service import Checker, CheckResult
from .store import Store

app = typer.Typer(help="Ürün fiyatlarını takip edin, düşünce haber alın.", no_args_is_help=True, add_completion=False)
console = Console()

DB_OPTION = Annotated[
    Path,
    typer.Option("--db", envvar="PRICEWATCH_DB", help="Veritabanı dosyası"),
]
DEFAULT_DB = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "pricewatch" / "pricewatch.db"

SPARKS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[Decimal]) -> str:
    if not values:
        return ""
    lo, hi = min(values), max(values)
    if lo == hi:
        return SPARKS[3] * len(values)
    return "".join(SPARKS[int((v - lo) / (hi - lo) * (len(SPARKS) - 1))] for v in values)


def _run(store: Store, ids: list[int] | None = None) -> list[CheckResult]:
    async def go() -> list[CheckResult]:
        fetcher = Fetcher()
        try:
            products = store.all() if not ids else [p for p in store.all() if p.id in ids]
            return await Checker(store, fetcher, notify.from_env()).check_all(products)
        finally:
            await fetcher.aclose()

    return asyncio.run(go())


def _print_results(results: list[CheckResult]) -> None:
    table = Table(show_lines=False)
    for col, kw in [
        ("#", {"justify": "right"}),
        ("Ürün", {"max_width": 48}),
        ("Fiyat", {"justify": "right"}),
        ("Değişim", {"justify": "right"}),
        ("Durum", {}),
    ]:
        table.add_column(col, **kw)  # type: ignore[arg-type]
    for r in results:
        p = r.product
        if r.error:
            table.add_row(str(p.id), p.title or p.url, "—", "", f"[red]{r.error}[/]")
            continue
        assert r.price is not None
        ch = r.change_percent
        change = "" if ch is None else f"[{'green' if ch < 0 else 'red' if ch > 0 else 'dim'}]{ch:+.2f}%[/]"
        status = "[green]stokta[/]" if r.in_stock else "[red]stokta yok[/]" if r.in_stock is False else ""
        if r.alerts:
            status += " 🔔"
        table.add_row(str(p.id), p.title or p.url, format_price(r.price, p.currency), change, status)
    console.print(table)
    for r in results:
        for a in r.alerts:
            console.print(f"🔔 [bold]{a.title}[/]: {a.message}")


@app.command()
def add(
    url: str,
    target: Annotated[str | None, typer.Option("--target", "-t", help="Hedef fiyat, ör. 1.249,90")] = None,
    selector: Annotated[str | None, typer.Option(help="Yapısal veri yoksa fiyatın CSS seçicisi")] = None,
    db: DB_OPTION = DEFAULT_DB,
) -> None:
    """Takip listesine ürün ekler ve ilk fiyatı okur."""
    if not url.startswith(("http://", "https://")):
        raise typer.BadParameter("adres http:// veya https:// ile başlamalı")
    target_price = parse_price(target) if target else None
    if target and target_price is None:
        raise typer.BadParameter(f"geçersiz hedef fiyat: {target}")
    with Store(db) as store:
        if store.find(url):
            console.print("[yellow]Bu ürün zaten takip ediliyor.[/]")
            raise typer.Exit(1)
        product = store.add(url, target_price, selector)
        _print_results(_run(store, [product.id]))


@app.command("list")
def list_(db: DB_OPTION = DEFAULT_DB) -> None:
    """Takip edilen ürünleri son fiyat ve fiyat geçmişiyle listeler."""
    with Store(db) as store:
        products = store.all()
        if not products:
            console.print("Henüz ürün yok. Eklemek için: [bold]pricewatch add <adres>[/]")
            return
        table = Table()
        for col in ("#", "Ürün", "Son fiyat", "En düşük", "Hedef", "Geçmiş"):
            table.add_column(col, justify="right" if col != "Ürün" else "left", max_width=48 if col == "Ürün" else None)
        for p in products:
            prices = [c.price for c in store.history(p.id, 30) if c.price is not None]
            last = store.last_good(p.id)
            low = store.lowest(p.id)
            hit = p.target is not None and last is not None and last.price is not None and last.price <= p.target
            table.add_row(
                str(p.id),
                p.title or p.url,
                format_price(last.price, p.currency) if last and last.price else "—",
                format_price(low, p.currency) if low else "—",
                (f"[green]{format_price(p.target, p.currency)}[/]" if hit else format_price(p.target, p.currency))
                if p.target
                else "—",
                sparkline(prices),
            )
        console.print(table)


@app.command()
def check(
    ids: Annotated[list[int] | None, typer.Argument(help="Sadece bu ürünler")] = None, db: DB_OPTION = DEFAULT_DB
) -> None:
    """Tüm ürünlerin (veya verilenlerin) fiyatını şimdi kontrol eder."""
    with Store(db) as store:
        if not store.all():
            console.print("Takip edilen ürün yok.")
            return
        results = _run(store, ids)
        _print_results(results)
        if all(r.error for r in results):
            raise typer.Exit(2)


@app.command()
def history(product_id: int, limit: int = 20, db: DB_OPTION = DEFAULT_DB) -> None:
    """Bir ürünün fiyat geçmişini gösterir."""
    with Store(db) as store:
        p = store.get(product_id)
        if not p:
            raise typer.BadParameter(f"{product_id} numaralı ürün yok")
        checks = store.history(product_id, limit)
        console.print(f"[bold]{p.title or p.url}[/]\n{p.url}\n")
        console.print(sparkline([c.price for c in checks if c.price is not None]))
        table = Table()
        for col in ("Tarih", "Fiyat", "Stok", "Not"):
            table.add_column(col)
        for c in checks:
            table.add_row(
                c.checked_at.astimezone().strftime("%d.%m.%Y %H:%M"),
                format_price(c.price, p.currency) if c.price else "—",
                "evet" if c.in_stock else "hayır" if c.in_stock is False else "",
                c.error or "",
            )
        console.print(table)


@app.command()
def target(
    product_id: int,
    price: Annotated[str, typer.Argument(help="Yeni hedef; kaldırmak için 'yok'")],
    db: DB_OPTION = DEFAULT_DB,
) -> None:
    """Hedef fiyatı değiştirir."""
    with Store(db) as store:
        if not store.get(product_id):
            raise typer.BadParameter(f"{product_id} numaralı ürün yok")
        value = None if price.lower() in {"yok", "none", "-"} else parse_price(price)
        if price.lower() not in {"yok", "none", "-"} and value is None:
            raise typer.BadParameter(f"geçersiz fiyat: {price}")
        store.update(product_id, target=value)
        console.print("Hedef güncellendi.")


@app.command()
def remove(product_id: int, db: DB_OPTION = DEFAULT_DB) -> None:
    """Ürünü ve geçmişini siler."""
    with Store(db) as store:
        if not store.remove(product_id):
            raise typer.BadParameter(f"{product_id} numaralı ürün yok")
    console.print("Silindi.")


@app.command()
def watch(
    every: Annotated[int, typer.Option(help="Kontrol aralığı (dakika)", min=5)] = 360,
    db: DB_OPTION = DEFAULT_DB,
) -> None:
    """Belirli aralıklarla kontrol eder (cron veya bir servis olarak çalıştırmak için)."""
    with Store(db) as store:
        console.print(f"Her {every} dakikada bir kontrol ediliyor. Durdurmak için Ctrl+C.")
        try:
            while True:
                _print_results(_run(store))
                time.sleep(every * 60)
        except KeyboardInterrupt:
            console.print("Durduruldu.")


@app.command()
def export(
    output: Annotated[Path | None, typer.Argument(help="Dosya; verilmezse ekrana")] = None, db: DB_OPTION = DEFAULT_DB
) -> None:
    """Tüm fiyat geçmişini CSV olarak dışa aktarır."""
    with Store(db) as store:
        fh = output.open("w", newline="", encoding="utf-8") if output else sys.stdout
        try:
            w = csv.writer(fh)
            w.writerow(["product_id", "title", "url", "checked_at", "price", "currency", "in_stock", "error"])
            for p in store.all():
                for c in store.history(p.id):
                    w.writerow(
                        [p.id, p.title, p.url, c.checked_at.isoformat(), c.price, p.currency, c.in_stock, c.error]
                    )
        finally:
            if output:
                fh.close()


def main() -> None:
    app()
