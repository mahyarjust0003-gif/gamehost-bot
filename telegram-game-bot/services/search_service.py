"""
services/search_service.py
==========================
Asynchronous web-search layer that gathers the raw game data the LLM
needs to produce accurate posts.

Uses DuckDuckGo's async text-search (``duckduckgo_search.AsyncDDGS``)
which requires no API key and is rate-limit-friendly for moderate use.
If you later need higher reliability or richer results, swap the
implementation of :meth:`SearchService.search` to call a paid API
(Serper, SerpAPI, Tavily, etc.) – the rest of the bot won't change.

The public entry point is :meth:`SearchService.search_game_info`, which
runs multiple targeted queries (specs, score/playtime, size/story) and
returns a single concatenated string suitable for inclusion in the LLM
user-prompt.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from duckduckgo_search import AsyncDDGS

from config import settings

logger = logging.getLogger(__name__)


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
            results: List[Dict[str, str]] = []
            async with AsyncDDGS() as ddgs:
                async for r in ddgs.atext(query, max_results=self.max_results):
                    results.append(
                        {
                            "title": r.get("title", ""),
                            "body": r.get("body", ""),
                            "href": r.get("href", ""),
                        }
                    )
            return results
        except Exception as exc:  # noqa: BLE001 – broad on purpose
            logger.error("Search failed for query '%s': %s", query, exc)
            return []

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
