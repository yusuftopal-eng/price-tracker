"""Polite, concurrent page fetching: robots.txt, one request at a time per shop, timeouts and retries."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from . import __version__

USER_AGENT = f"pricewatch/{__version__} (+https://github.com/yusuftopal-eng/price-tracker)"


class FetchError(Exception):
    pass


class Fetcher:
    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        per_host_delay: float = 1.0,
        retries: int = 2,
        respect_robots: bool = True,
    ) -> None:
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(15.0),
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"},
        )
        self.per_host_delay = per_host_delay
        self.retries = retries
        self.respect_robots = respect_robots
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._robots: dict[str, RobotFileParser | None] = {}

    async def aclose(self) -> None:
        await self.client.aclose()

    async def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            try:
                res = await self.client.get(origin + "/robots.txt")
                if res.status_code == 200:
                    rp = RobotFileParser()
                    rp.parse(res.text.splitlines())
                    self._robots[origin] = rp
                else:
                    self._robots[origin] = None  # no robots.txt: everything allowed
            except httpx.HTTPError:
                self._robots[origin] = None
        parser = self._robots[origin]
        return parser is None or parser.can_fetch(USER_AGENT, url)

    async def get(self, url: str) -> str:
        host = urlsplit(url).netloc
        if self.respect_robots and not await self._allowed(url):
            raise FetchError("robots.txt bu sayfanın otomatik okunmasına izin vermiyor")
        async with self._locks[host]:  # never hit the same shop in parallel
            last: Exception | None = None
            for attempt in range(self.retries + 1):
                if attempt:
                    await asyncio.sleep(0.5 * 2**attempt)
                try:
                    res = await self.client.get(url)
                except httpx.HTTPError as e:
                    last = FetchError(f"bağlantı hatası: {type(e).__name__}")
                    continue
                if res.status_code >= 500 or res.status_code == 429:
                    last = FetchError(f"sunucu hatası (HTTP {res.status_code})")
                    continue
                if res.status_code >= 400:
                    raise FetchError(f"sayfa açılamadı (HTTP {res.status_code})")
                await asyncio.sleep(self.per_host_delay)
                return res.text
            raise last or FetchError("bilinmeyen hata")
