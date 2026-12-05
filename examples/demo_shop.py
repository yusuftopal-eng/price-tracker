"""
A tiny local shop for trying pricewatch without touching real stores.

    uv run python examples/demo_shop.py          # serves http://127.0.0.1:8765
    uv run pricewatch add http://127.0.0.1:8765/kulaklik --target 1200

Each product page publishes schema.org JSON-LD; prices move a little every time a page is requested.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PRODUCTS = {
    "kulaklik": ("Kablosuz Kulaklık X200", [1499.90, 1449.90, 1399.90, 1449.90, 1299.90, 1249.00, 1189.00]),
    "kahve-makinesi": ("Filtre Kahve Makinesi", [2299.00, 2299.00, 2349.00, 2199.00, 2199.00, 2099.00, 2149.00]),
    "kitap": ("Temiz Kod (Ciltsiz)", [289.50, 289.50, 279.00, 279.00, 264.90, 264.90, 249.90]),
}
hits: dict[str, int] = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        slug = self.path.strip("/")
        if slug == "robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain")
        if slug not in PRODUCTS:
            return self._send(404, "not found", "text/plain")
        name, prices = PRODUCTS[slug]
        i = hits.get(slug, 0)
        hits[slug] = i + 1
        price = prices[min(i, len(prices) - 1)]
        data = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": name,
            "offers": {
                "@type": "Offer",
                "price": price,
                "priceCurrency": "TRY",
                "availability": "https://schema.org/InStock",
            },
        }
        ld = f"<script type='application/ld+json'>{json.dumps(data)}</script>"
        html = f"<!doctype html><title>{name}</title>{ld}<h1>{name}</h1>"
        self._send(200, html, "text/html; charset=utf-8")

    def _send(self, status: int, body: str, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    print("Demo shop on http://127.0.0.1:8765 —", ", ".join(PRODUCTS))
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
