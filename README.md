# pricewatch

[![CI](https://github.com/yusuftopal-eng/price-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/yusuftopal-eng/price-tracker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A command-line price tracker: add product links, check them on a schedule, and get a Discord/Slack or e-mail
notification when a price drops below your target, hits a new low, or comes back in stock.

![Terminal output](docs/terminal.svg)

## How it reads prices

Most online shops publish machine-readable product data for search engines. pricewatch reads that instead of
scraping the page layout, so it keeps working when a shop redesigns its site:

1. **JSON-LD** (`schema.org/Product` → `Offer` / `AggregateOffer`, including `@graph` documents)
2. **Microdata** (`itemprop="price"`)
3. **Meta tags** (`product:price:amount`)
4. A **CSS selector** you provide, for shops without structured data (`--selector ".price"`)

Prices are parsed with `Decimal`, and both `1.299,90 TL` and `1,299.90` are understood correctly.

## Being a good citizen

- Respects `robots.txt` and identifies itself with a descriptive User-Agent.
- Never sends two requests to the same shop at once and waits between them; different shops are checked in parallel.
- Retries only on network errors, `5xx` and `429`, with exponential backoff.

Check each shop's terms of use before tracking it, and keep the interval reasonable (the default is every 6 hours).

## Install and use

```bash
uv tool install git+https://github.com/yusuftopal-eng/price-tracker   # or: pipx install ...

pricewatch add https://shop.example/product/123 --target 1.250
pricewatch add https://other.example/item --selector ".product-price"
pricewatch check            # check everything now
pricewatch list             # last price, lowest price, target, sparkline of recent prices
pricewatch history 1        # full history of product 1
pricewatch target 1 1.100   # change the target ("yok" removes it)
pricewatch export prices.csv
pricewatch watch --every 360
```

Try it without touching a real shop: `uv run python examples/demo_shop.py` serves three products on
`http://127.0.0.1:8765/` whose prices change on every request.

### Notifications

Set any of these (see `.env.example`):

| Variable | Purpose |
|---|---|
| `PRICEWATCH_WEBHOOK_URL` | Discord or Slack incoming webhook |
| `PRICEWATCH_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `PRICEWATCH_EMAIL_TO` | E-mail via SMTP (STARTTLS) |

Alerts fire on **transitions** only: crossing the target, a new all-time low, or returning to stock — not on every
check while the price stays low. A failing notifier never stops the remaining checks.

### Scheduling

`pricewatch watch` runs in the foreground. On a server, cron is simpler:

```cron
17 */6 * * * PRICEWATCH_WEBHOOK_URL=https://discord.com/api/webhooks/... /home/me/.local/bin/pricewatch check
```

## Development

```bash
uv sync
uv run pytest            # 29 tests, network fully mocked with httpx.MockTransport
uv run ruff check . && uv run mypy src
```

```
src/pricewatch/
  money.py     price parsing and Turkish formatting
  extract.py   JSON-LD / microdata / meta / selector extraction
  fetch.py     async fetcher: robots.txt, per-shop serialisation, retries
  store.py     SQLite: products and every check (including failures)
  service.py   check orchestration and alert rules
  notify.py    webhook and SMTP notifiers
  cli.py       Typer + Rich interface
```

---

## Türkçe özet

Ürün linklerini ekleyip fiyatlarını düzenli kontrol eden, fiyat hedefin altına inince, en düşük seviyeye gelince veya
tekrar stoğa girince Discord/Slack ya da e-posta ile haber veren komut satırı aracı. Fiyatı sayfa tasarımından değil,
mağazaların arama motorları için yayımladığı yapısal veriden (JSON-LD, microdata) okur; bu yüzden site tasarımı değişince
bozulmaz. robots.txt kurallarına uyar, aynı mağazaya aynı anda tek istek atar. Kurulum: `uv tool install` ile, kullanım:
`pricewatch add <link> --target 1.250`.

## License

MIT
