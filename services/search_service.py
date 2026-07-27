"""
services/search_service.py
==========================
Asynchronous web-search layer that gathers the raw game data the LLM
needs to produce accurate posts.

Uses DuckDuckGo's text search via the ``duckduckgo_search`` package,
which requires no API key and is rate-limit-friendly for moderate use.
If you later need higher reliability or richer results, swap the
implementation of :meth:`SearchService.search` to call a paid API
(Serper, SerpAPI, Tavily, etc.) – the rest of the bot won't change.

Compatibility note
------------------
The ``duckduckgo_search`` package has changed its async API multiple
times across major versions:

* v2.x – v5.x:  ``from duckduckgo_search import AsyncDDGS``
                 ``async with AsyncDDGS() as ddgs: async for r in ddgs.atext(...)``
* v6.x – v7.x:  ``AsyncDDGS()`` removed; use ``DDGS()`` with
                 ``async with DDGS() as ddgs: await ddgs.atext(...)``
                 (``atext`` returns a list, not an async iterator).
* v8.x+:        ``DDGS().atext()`` is a sync method; run it in a
                 thread via ``asyncio.to_thread`` to stay non-blocking.

This module tries multiple import strategies and falls back gracefully,
so the bot keeps working regardless of which version Render installs.
The public entry point is :meth:`SearchService.search_game_info`, which
runs multiple targeted queries (specs, score/playtime, size/story) and
returns a single concatenated string suitable for inclusion in the LLM
user-prompt.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List

from config import settings

logger = logging.getLogger(__name__)

# ── Import the DuckDuckGo client (handle multiple package versions) ──

# We support three shapes of the library:
#   1. ``AsyncDDGS`` (older: v2–v5) — async context manager + async iterator
#   2. ``DDGS`` with async ``atext`` (v6–v7) — async context manager,
#      ``atext`` returns a list
#   3. ``DDGS`` with sync ``text`` (v8+) — run via asyncio.to_thread
_DUCKDUCKGO_ASYNC_MODE: str = "none"
try:
    from duckduckgo_search import AsyncDDGS  # type: ignore

    _DUCKDUCKGO_ASYNC_MODE = "asyncddgs"
    logger.debug("duckduckgo_search: using AsyncDDGS (legacy v2-v5 API)")
except ImportError:
    try:
        from duckduckgo_search import DDGS  # type: ignore

        # Probe which atext/text variant exists.  We do this lazily at
        # first call because the methods may be bound at instance level.
        _DUCKDUCKGO_ASYNC_MODE = "ddgs"
        logger.debug("duckduckgo_search: using DDGS (modern API)")
    except ImportError as exc:  # pragma: no cover
        _DUCKDUCKGO_ASYNC_MODE = "none"
        logger.warning(
            "duckduckgo_search is not installed — web search disabled. "
            "Original error: %s",
            exc,
        )


class SearchService:
    """Fetch game information from the web asynchronously."""

    def __init__(self, max_results: int | None = None) -> None:
        self.max_results = max_results or settings.SEARCH_MAX_RESULTS

    # ── Public API ───────────────────────────────────────────────────

    async def search_game_info(self, game_name: str) -> str:
        """Run targeted searches and return a consolidated context string.

        Parameters
        ----------
        game_name:
            The game title exactly as Mahyar typed it.

        Returns
        -------
        str
            A multi-section string of titles + snippets + URLs.  If all
            searches fail, a short fallback note is returned so the LLM
            can still attempt to generate content from its training data.
        """
        if _DUCKDUCKGO_ASYNC_MODE == "none":
            return (
                f"Web search is unavailable (duckduckgo_search not installed). "
                f"Generate the posts for '{game_name}' using your own knowledge."
            )

        queries = [
            f'"{game_name}" PC game minimum system requirements processor RAM graphics',
            f'"{game_name}" metacritic score how long to beat playtime hours',
            f'"{game_name}" PC game download size GB story gameplay review',
        ]

        sections: List[str] = []
        for query in queries:
            results = await self._search(query)
            if results:
                block = self._format_results(query, results)
                sections.append(block)

        if not sections:
            logger.warning("No search results found for '%s'", game_name)
            return (
                f"No web search results were found for '{game_name}'. "
                "Please generate the posts using your own knowledge of the game."
            )

        return "\n\n---\n\n".join(sections)

    # ── Internal helpers ─────────────────────────────────────────────

    async def _search(self, query: str) -> List[Dict[str, str]]:
        """Execute a single async text search via DuckDuckGo.

        Returns an empty list on any error – the caller handles the
        "no results" case gracefully.
        """
        try:
            if _DUCKDUCKGO_ASYNC_MODE == "asyncddgs":
                return await self._search_legacy_asyncddgs(query)
            elif _DUCKDUCKGO_ASYNC_MODE == "ddgs":
                return await self._search_ddgs(query)
            else:
                return []
        except Exception as exc:  # noqa: BLE001 – broad on purpose
            logger.error("Search failed for query '%s': %s", query, exc)
            return []

    async def _search_legacy_asyncddgs(self, query: str) -> List[Dict[str, str]]:
        """Search using the v2–v5 ``AsyncDDGS`` API (async iterator)."""
        results: List[Dict[str, str]] = []
        # AsyncDDGS supports async context manager + async iteration.
        async with AsyncDDGS() as ddgs:  # type: ignore[name-defined]
            # ``atext`` may return either an async iterator (v2–v4) or a
            # coroutine resolving to a list (v5).  Handle both.
            atext = ddgs.atext(query, max_results=self.max_results)
            if hasattr(atext, "__aiter__"):
                async for r in atext:  # type: ignore[union-attr]
                    results.append(self._normalize(r))
            elif hasattr(atext, "__await__"):
                for r in await atext:  # type: ignore[misc]
                    results.append(self._normalize(r))
            else:
                # Synchronous iterable fallback.
                for r in atext:  # type: ignore[assignment]
                    results.append(self._normalize(r))
        return results

    async def _search_ddgs(self, query: str) -> List[Dict[str, str]]:
        """Search using the modern ``DDGS`` API (v6+).

        ``DDGS`` itself is a synchronous class.  ``atext`` may be either:
          * an async method returning a list (v6–v7), or
          * absent — in which case we fall back to sync ``text`` wrapped
            in ``asyncio.to_thread`` so the event loop isn't blocked (v8+).
        """
        results: List[Dict[str, str]] = []

        # Try async ``atext`` first (v6–v7).
        ddgs = DDGS()  # type: ignore[name-defined]
        atext = getattr(ddgs, "atext", None)
        if atext is not None and callable(atext):
            maybe_coro = atext(query, max_results=self.max_results)
            if hasattr(maybe_coro, "__await__"):
                raw = await maybe_coro  # type: ignore[misc]
            else:
                raw = maybe_coro
            for r in raw:
                results.append(self._normalize(r))
            return results

        # Fallback: sync ``text`` (v8+) — run in a worker thread.
        text_fn = getattr(ddgs, "text", None)
        if text_fn is not None and callable(text_fn):
            raw = await asyncio.to_thread(
                text_fn, query, max_results=self.max_results
            )
            for r in raw:
                results.append(self._normalize(r))
            return results

        logger.warning(
            "Neither DDGS.atext nor DDGS.text is available — "
            "duckduckgo_search API may have changed again."
        )
        return []

    @staticmethod
    def _normalize(raw: Any) -> Dict[str, str]:
        """Normalize a raw search result into a flat dict.

        DuckDuckGo returns different keys across versions:
          - v2–v7: ``title``, ``body``/``content``, ``href``
          - v8+:   ``title``, ``description``/``body``, ``url``/``href``
        """
        return {
            "title": str(raw.get("title") or raw.get("name") or ""),
            "body": str(
                raw.get("body")
                or raw.get("content")
                or raw.get("description")
                or raw.get("snippet")
                or ""
            ),
            "href": str(raw.get("href") or raw.get("url") or raw.get("link") or ""),
        }

    @staticmethod
    def _format_results(query: str, results: List[Dict[str, str]]) -> str:
        """Pretty-print a batch of search results for the LLM."""
        lines = [f"SEARCH QUERY: {query}"]
        for i, r in enumerate(results, 1):
            lines.append(
                f"\n[{i}] {r['title']}\n"
                f"    {r['body']}\n"
                f"    Source: {r['href']}"
            )
        return "\n".join(lines)
