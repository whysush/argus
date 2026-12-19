"""Headless Chrome through Playwright, with an empty temporary profile. Used for web pages and for drawing posters."""
from __future__ import annotations

import asyncio
import gzip
import html
import json
import re
import socket
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Awaitable, Callable, TYPE_CHECKING
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

from argus.llm import Stopped

if TYPE_CHECKING:
    from argus.llm import StopToken

OFFLINE = "the web is unavailable: there is no network connection."
READ_JS = """() => {
  const root = document.querySelector('article') || document.querySelector('main') || document.body;
  if (!root) return '';
  const parts = [...root.querySelectorAll('h1,h2,h3,p,li,pre,td')]
    .filter(e => !e.closest('nav,header,footer,aside,form')).map(e => e.innerText.trim()).filter(t => t.length > 40);
  return [...new Set(parts)].join('\\n').slice(0, 60000) || root.innerText.slice(0, 60000);
}"""


def online(host: str = "en.wikipedia.org") -> bool:
    try:
        socket.create_connection((host, 443), timeout=3).close()
        return True
    except OSError:
        return False


def run(job: Callable[[Any], Awaitable[Any]], stop: "StopToken | None" = None) -> Any:
    """Start Chrome, run `job(context)`, and close Chrome again. STOP cancels the job."""
    async def main() -> Any:
        from playwright.async_api import async_playwright
        task = asyncio.current_task()
        loop = asyncio.get_running_loop()
        if stop and task:
            stop.on_set(lambda: loop.call_soon_threadsafe(task.cancel))
        async with async_playwright() as driver:
            chrome = await driver.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu"])
            try:
                return await job(await chrome.new_context(locale="en-US", accept_downloads=False))
            finally:
                await chrome.close()
    try:
        return asyncio.run(main())
    except asyncio.CancelledError as error:
        raise Stopped() from error


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Argus/1.0 (desktop assistant)"})
    with urllib.request.urlopen(request, timeout=8) as reply:
        data = reply.read()
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def wikipedia(query: str) -> list[dict[str, str]]:
    found = json.loads(fetch("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=3&srsearch=" + quote(query)))
    return [{"title": r["title"], "url": "https://en.wikipedia.org/wiki/" + quote(r["title"].replace(" ", "_"))}
            for r in found["query"]["search"]]


def news(query: str) -> list[dict[str, str]]:
    feed = ElementTree.fromstring(fetch("https://news.google.com/rss/search?hl=en-US&q=" + quote(query)))
    return [{"title": i.findtext("title") or "", "url": i.findtext("link") or ""} for i in list(feed.iter("item"))[:4]]


def stackoverflow(query: str) -> list[dict[str, str]]:
    found = json.loads(fetch("https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance&pagesize=2"
                             "&site=stackoverflow&q=" + quote(query)))
    return [{"title": html.unescape(r["title"]), "url": r["link"]} for r in found["items"]]


def searx(query: str, base: str) -> list[dict[str, str]]:
    found = json.loads(fetch(f"{base.rstrip('/')}/search?format=json&q={quote(query)}"))
    return [{"title": r["title"], "url": r["url"]} for r in found["results"][:7]]


def search(query: str, searx_url: str = "") -> list[dict[str, str]]:
    """Ask several open sources at once. The big search engines show a CAPTCHA to automated browsers, and Argus does not
    try to get past it. A SearXNG server set in the config replaces these sources."""
    engines: list[Callable[[str], list[dict[str, str]]]] = [wikipedia, news, stackoverflow]
    if searx_url:
        engines = [lambda q: searx(q, searx_url)]

    def ask(engine: Callable[[str], list[dict[str, str]]]) -> list[dict[str, str]]:
        try:
            return engine(query)
        except (OSError, ValueError, KeyError, ElementTree.ParseError):
            return []
    with ThreadPoolExecutor(len(engines)) as pool:
        return [r for results in pool.map(ask, engines) for r in results
                if urlparse(r["url"]).scheme in ("http", "https")]


async def read(context: Any, url: str) -> dict[str, str] | None:
    """Readable text of one page, or None when it does not load or has almost no text."""
    page = await context.new_page()
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=10000)
        if not response or response.status >= 400:
            return None
        if "news.google.com" in url:  # A news link forwards to the article with a script.
            await page.wait_for_url(lambda now: "google.com" not in now, wait_until="domcontentloaded", timeout=7000)
        text = re.sub(r"[ \t]+", " ", await page.evaluate(READ_JS))
        title = (await page.title()).strip()
        return {"url": page.url, "title": title or url, "text": text} if len(text) > 200 else None
    except Exception:
        return None
    finally:
        await page.close()
