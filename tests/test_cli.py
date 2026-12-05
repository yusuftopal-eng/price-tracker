from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from pricewatch import cli
from pricewatch.fetch import Fetcher

from .conftest import Shop

runner = CliRunner()


@pytest.fixture(autouse=True)
def fake_network(monkeypatch: pytest.MonkeyPatch, make_client: Callable[[], httpx.AsyncClient]) -> None:
    monkeypatch.setattr(cli, "Fetcher", lambda: Fetcher(make_client(), per_host_delay=0))
    monkeypatch.delenv("PRICEWATCH_WEBHOOK_URL", raising=False)


def test_full_flow(tmp_path: Path, shop: Shop) -> None:
    db = ["--db", str(tmp_path / "p.db")]
    shop.product("/kulaklik", "1499.90", name="Kablosuz Kulaklık")

    r = runner.invoke(cli.app, ["add", "https://shop.test/kulaklik", "--target", "1.299,90", *db])
    assert r.exit_code == 0, r.output
    assert "1.499,90 ₺" in r.output
    assert runner.invoke(cli.app, ["add", "https://shop.test/kulaklik", *db]).exit_code == 1

    shop.product("/kulaklik", "1249", name="Kablosuz Kulaklık")
    r = runner.invoke(cli.app, ["check", *db])
    assert "-16.73%" in r.output and "hedefinizin altına indi" in r.output

    r = runner.invoke(cli.app, ["list", *db])
    assert "Kablosuz Kulaklık" in r.output and "1.249,00 ₺" in r.output

    r = runner.invoke(cli.app, ["history", "1", *db])
    assert r.output.count("₺") >= 2

    out = tmp_path / "h.csv"
    assert runner.invoke(cli.app, ["export", str(out), *db]).exit_code == 0
    assert out.read_text().count("\n") == 3

    assert runner.invoke(cli.app, ["target", "1", "yok", *db]).exit_code == 0
    assert runner.invoke(cli.app, ["remove", "1", *db]).exit_code == 0
    assert "Henüz ürün yok" in runner.invoke(cli.app, ["list", *db]).output


def test_validation(tmp_path: Path) -> None:
    db = ["--db", str(tmp_path / "p.db")]
    assert runner.invoke(cli.app, ["add", "shop.test/x", *db]).exit_code != 0
    assert runner.invoke(cli.app, ["add", "https://shop.test/x", "--target", "abc", *db]).exit_code != 0
    assert runner.invoke(cli.app, ["history", "42", *db]).exit_code != 0


def test_sparkline() -> None:
    from decimal import Decimal

    assert cli.sparkline([Decimal(1), Decimal(5), Decimal(9)]) == "▁▄█"
    assert cli.sparkline([Decimal(3)] * 3) == "▄▄▄"
    assert cli.sparkline([]) == ""
