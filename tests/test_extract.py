from decimal import Decimal
from pathlib import Path

import pytest

from pricewatch.extract import PriceNotFound, extract
from pricewatch.money import detect_currency, format_price, parse_price

PAGES = Path(__file__).parent / "pages"


def page(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.299,90 TL", "1299.90"),
        ("1,299.90", "1299.90"),
        ("₺1.299", "1299.00"),
        ("12.5", "12.50"),
        (" 34999 ", "34999.00"),
        (1299.9, "1299.90"),
        (34999, "34999.00"),
        ("1.234.567,8", "1234567.80"),
    ],
)
def test_parse_price(raw: object, expected: str) -> None:
    assert parse_price(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "Fiyat yok", "0", "0,00", True, -5])
def test_parse_price_rejects(raw: object) -> None:
    assert parse_price(raw) is None


def test_currency_and_format() -> None:
    assert detect_currency("1.299 TL") == "TRY"
    assert detect_currency("EUR") == "EUR"
    assert detect_currency("ücretsiz") is None
    assert format_price(Decimal("1299.9"), "TRY") == "1.299,90 ₺"
    assert format_price(Decimal("5"), None) == "5,00"


def test_json_ld_wins_over_visible_text() -> None:
    r = extract(page("jsonld.html"))
    assert (r.price, r.currency, r.title, r.in_stock, r.method) == (
        Decimal("1299.90"),
        "TRY",
        "Kablosuz Kulaklık X200",
        True,
        "json-ld",
    )


def test_json_ld_graph_aggregate_offer_and_broken_block() -> None:
    r = extract(page("graph.html"))
    assert r.price == Decimal("34999.00")
    assert r.in_stock is False
    assert r.title == 'Dizüstü Bilgisayar 15"'


def test_microdata() -> None:
    r = extract(page("microdata.html"))
    assert (r.price, r.currency, r.title, r.in_stock, r.method) == (
        Decimal("189.50"),
        "TRY",
        "Suç ve Ceza",
        True,
        "microdata",
    )


def test_meta_tags() -> None:
    r = extract(page("meta.html"))
    assert (r.price, r.currency, r.title, r.method) == (Decimal("2749.00"), "TRY", "Koşu Ayakkabısı", "meta")


def test_selector_fallback_and_errors() -> None:
    with pytest.raises(PriceNotFound, match="--selector"):
        extract(page("plain.html"))
    r = extract(page("plain.html"), selector=".fiyat .tutar")
    assert (r.price, r.currency, r.method) == (Decimal("649.99"), "TRY", "selector")
    with pytest.raises(PriceNotFound, match="matched nothing"):
        extract(page("plain.html"), selector=".yok")
