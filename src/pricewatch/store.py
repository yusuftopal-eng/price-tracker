"""SQLite storage for tracked products and their price history."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id         INTEGER PRIMARY KEY,
    url        TEXT NOT NULL UNIQUE,
    title      TEXT,
    target     TEXT,
    selector   TEXT,
    currency   TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    checked_at TEXT NOT NULL,
    price      TEXT,
    in_stock   INTEGER,
    error      TEXT
);
CREATE INDEX IF NOT EXISTS ix_checks_product ON checks(product_id, checked_at);
"""


@dataclass(frozen=True)
class Product:
    id: int
    url: str
    title: str | None
    target: Decimal | None
    selector: str | None
    currency: str | None


@dataclass(frozen=True)
class Check:
    checked_at: datetime
    price: Decimal | None
    in_stock: bool | None
    error: str | None


def _dec(v: str | None) -> Decimal | None:
    return Decimal(v) if v is not None else None


class Store:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # --- products ------------------------------------------------------------------------

    def add(self, url: str, target: Decimal | None = None, selector: str | None = None) -> Product:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO products (url, target, selector, created_at) VALUES (?, ?, ?, ?)",
                (url, str(target) if target is not None else None, selector, datetime.now(UTC).isoformat()),
            )
        product = self.get(int(cur.lastrowid or 0))
        assert product
        return product

    def get(self, product_id: int) -> Product | None:
        row = self.db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        return self._product(row) if row else None

    def find(self, url: str) -> Product | None:
        row = self.db.execute("SELECT * FROM products WHERE url = ?", (url,)).fetchone()
        return self._product(row) if row else None

    def all(self) -> list[Product]:
        return [self._product(r) for r in self.db.execute("SELECT * FROM products ORDER BY id")]

    def update(self, product_id: int, **fields: object) -> None:
        allowed = {"title", "target", "selector", "currency"}
        cols = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in fields.items() if k in allowed}
        if not cols:
            return
        sql = ", ".join(f"{k} = ?" for k in cols)
        with self.db:
            self.db.execute(f"UPDATE products SET {sql} WHERE id = ?", (*cols.values(), product_id))  # noqa: S608

    def remove(self, product_id: int) -> bool:
        with self.db:
            return self.db.execute("DELETE FROM products WHERE id = ?", (product_id,)).rowcount > 0

    @staticmethod
    def _product(r: sqlite3.Row) -> Product:
        return Product(r["id"], r["url"], r["title"], _dec(r["target"]), r["selector"], r["currency"])

    # --- checks --------------------------------------------------------------------------

    def record(
        self,
        product_id: int,
        price: Decimal | None,
        in_stock: bool | None,
        error: str | None = None,
        at: datetime | None = None,
    ) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO checks (product_id, checked_at, price, in_stock, error) VALUES (?, ?, ?, ?, ?)",
                (
                    product_id,
                    (at or datetime.now(UTC)).isoformat(),
                    str(price) if price is not None else None,
                    None if in_stock is None else int(in_stock),
                    error,
                ),
            )

    def history(self, product_id: int, limit: int | None = None) -> list[Check]:
        sql = "SELECT * FROM checks WHERE product_id = ? ORDER BY checked_at DESC, id DESC"
        rows = self.db.execute(sql + (" LIMIT ?" if limit else ""), (product_id, limit) if limit else (product_id,))
        out = [
            Check(
                datetime.fromisoformat(r["checked_at"]),
                _dec(r["price"]),
                None if r["in_stock"] is None else bool(r["in_stock"]),
                r["error"],
            )
            for r in rows
        ]
        return out[::-1]

    def last_good(self, product_id: int) -> Check | None:
        row = self.db.execute(
            "SELECT * FROM checks WHERE product_id = ? AND price IS NOT NULL ORDER BY checked_at DESC, id DESC LIMIT 1",
            (product_id,),
        ).fetchone()
        if not row:
            return None
        return Check(
            datetime.fromisoformat(row["checked_at"]),
            _dec(row["price"]),
            None if row["in_stock"] is None else bool(row["in_stock"]),
            None,
        )

    def lowest(self, product_id: int) -> Decimal | None:
        row = self.db.execute(
            "SELECT MIN(CAST(price AS REAL)) AS m FROM checks WHERE product_id = ? AND price IS NOT NULL", (product_id,)
        ).fetchone()
        return Decimal(str(row["m"])).quantize(Decimal("0.01")) if row and row["m"] is not None else None
