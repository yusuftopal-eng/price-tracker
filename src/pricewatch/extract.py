"""
Finds the price on a product page using structured data that shops publish for search engines.

Order of preference: JSON-LD (schema.org Product/Offer) → microdata (itemprop="price") →
OpenGraph/product meta tags → a CSS selector supplied by the user. Layout-based scraping is deliberately
avoided: structured data survives redesigns, CSS classes do not.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from bs4 import BeautifulSoup, Tag

from .money import detect_currency, parse_price


@dataclass(frozen=True)
class Extracted:
    price: Decimal
    currency: str | None
    title: str | None
    in_stock: bool | None
    method: str


class PriceNotFound(Exception):
    pass


def extract(html: str, selector: str | None = None) -> Extracted:
    soup = BeautifulSoup(html, "lxml")
    title = _title(soup)
    for finder in (_from_json_ld, _from_microdata, _from_meta):
        found = finder(soup, title)
        if found:
            return found
    if selector:
        el = soup.select_one(selector)
        price = parse_price(el.get_text(" ", strip=True)) if el else None
        if price:
            return Extracted(price, detect_currency(el.get_text() if el else None), title, None, "selector")
        raise PriceNotFound(f"selector {selector!r} matched nothing with a price")
    raise PriceNotFound("no structured price data on the page (try --selector)")


def _title(soup: BeautifulSoup) -> str | None:
    for attrs in ({"property": "og:title"}, {"name": "twitter:title"}):
        tag = soup.find("meta", attrs=attrs)
        if isinstance(tag, Tag) and tag.get("content"):
            return str(tag["content"]).strip()
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    return None


def _walk(node: Any) -> Any:
    """Yields every dict in a JSON-LD document, including inside @graph and nested lists."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _types(d: dict[str, Any]) -> set[str]:
    t = d.get("@type", [])
    return {x.split("/")[-1] for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def _availability(value: object) -> bool | None:
    if not isinstance(value, str):
        return None
    v = value.rsplit("/", 1)[-1].lower()
    if v in {"instock", "limitedavailability", "onlineonly", "presale", "preorder"}:
        return True
    if v in {"outofstock", "soldout", "discontinued"}:
        return False
    return None


def _from_json_ld(soup: BeautifulSoup, title: str | None) -> Extracted | None:
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.get_text() or "null")
        except json.JSONDecodeError:
            continue  # shops sometimes ship broken JSON-LD; ignore that block only
        for node in _walk(data):
            if "Product" not in _types(node):
                continue
            offers = node.get("offers")
            offer_list = offers if isinstance(offers, list) else [offers]
            for offer in offer_list:
                if not isinstance(offer, dict):
                    continue
                price = parse_price(offer.get("price")) or parse_price(offer.get("lowPrice"))
                spec = offer.get("priceSpecification")
                if price is None and isinstance(spec, dict):
                    price = parse_price(spec.get("price"))
                if price:
                    return Extracted(
                        price,
                        offer.get("priceCurrency") or (spec or {}).get("priceCurrency"),
                        str(node.get("name") or title or "").strip() or None,
                        _availability(offer.get("availability")),
                        "json-ld",
                    )
    return None


def _from_microdata(soup: BeautifulSoup, title: str | None) -> Extracted | None:
    el = soup.find(attrs={"itemprop": "price"})
    if not isinstance(el, Tag):
        return None
    price = parse_price(el.get("content") or el.get_text(" ", strip=True))
    if not price:
        return None
    cur = soup.find(attrs={"itemprop": "priceCurrency"})
    currency = (
        str(cur.get("content") or cur.get_text(strip=True)) if isinstance(cur, Tag) else detect_currency(el.get_text())
    )
    avail = soup.find(attrs={"itemprop": "availability"})
    in_stock = _availability(avail.get("href") or avail.get("content")) if isinstance(avail, Tag) else None
    name = soup.find(attrs={"itemprop": "name"})
    return Extracted(
        price, currency, name.get_text(strip=True) if isinstance(name, Tag) else title, in_stock, "microdata"
    )


def _from_meta(soup: BeautifulSoup, title: str | None) -> Extracted | None:
    for prop in ("product:price:amount", "og:price:amount"):
        tag = soup.find("meta", attrs={"property": prop})
        if isinstance(tag, Tag):
            price = parse_price(tag.get("content"))
            if price:
                cur = soup.find("meta", attrs={"property": prop.replace("amount", "currency")})
                currency = str(cur.get("content")) if isinstance(cur, Tag) else None
                return Extracted(price, currency, title, None, "meta")
    return None
