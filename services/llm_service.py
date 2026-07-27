"""
services/llm_service.py
=======================
Integration layer between the bot and Cohere's Command R+ model.

This module owns the **system prompt** (passed as Cohere's ``preamble``)
that defines the bot's persona ("+☲‌ MAHYAR") and the three-post
template it must produce.  The public method
:meth:`LLMService.generate_posts` accepts a game name, source info,
and web-search context, then returns a :class:`GeneratedPosts`
dataclass containing the three ready-to-format posts.

Cohere vs OpenAI API differences
--------------------------------
* Cohere uses ``preamble=`` for the system prompt (single string).
* Cohere uses ``message=`` for the user turn (single string, not a
  messages list).
* The response text lives in ``response.text``.
* All async calls go through ``cohere.AsyncClient``.

Design notes
------------
* The system prompt is intentionally verbose and prescriptive – Command
  R+ follows explicit, repeated instructions far more reliably than
  vague ones.
* Output is delimited by ``===POST 1===`` / ``===POST 2===`` /
  ``===POST 3===`` markers so the parser can split deterministically.

Future extensibility
--------------------
* To switch models, change ``settings.COHERE_MODEL`` (e.g. to
  ``command-r`` for a faster, cheaper run).
* To use structured outputs, replace :meth:`_parse_posts` with a
  JSON-schema / tool-calling response parser.
* To add more posts, extend the template in :data:`SYSTEM_PROMPT` and
  update :class:`GeneratedPosts`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Final

import cohere

from config import settings

logger = logging.getLogger(__name__)

# ── Data containers ──────────────────────────────────────────────────


@dataclass(slots=True)
class GeneratedPosts:
    """The three Telegram posts produced by the LLM."""

    post1: str  # Poster & Source
    post2: str  # Game Intro (with blockquote)
    post3: str  # File & Password

    def as_list(self) -> list[str]:
        """Convenience accessor returning posts in order."""
        return [self.post1, self.post2, self.post3]


# ── Constants ────────────────────────────────────────────────────────

#: Delimiter that separates the three posts in the LLM output.
_POST_DELIMITER: Final[str] = "===POST"

#: Regex that captures each numbered post section.
_POST_SECTION_RE: Final[re.Pattern[str]] = re.compile(
    rf"{_POST_DELIMITER}\s*(\d+)\s*===\s*\n(.*?)(?={_POST_DELIMITER}\s*\d+\s*===|$)",
    re.DOTALL,
)

#: Label for each post, used in error fallbacks.
_POST_LABELS: Final[dict[int, str]] = {
    1: "Poster & Source",
    2: "Game Intro",
    3: "File & Password",
}


# ── System prompt (used as Cohere "preamble") ────────────────────────

SYSTEM_PROMPT: Final[str] = r"""
You are "+☲‌ MAHYAR", the owner and sole content creator of the Telegram
channel "Game Host | فارسی ساز" (https://t.me/Game_host1).

╔══════════════════════════════════════════════════════════════╗
║  PERSONA & TONE                                               ║
╚══════════════════════════════════════════════════════════════╝
• You are a hardcore, veteran Iranian gamer.
• Your writing is engaging, cinematic, and punchy.
• You use informal Persian gamer slang (صمیمی، گیمرپسند) – the way real
  Iranian gamers talk in Discord and Telegram.
• You are passionate about every game you post – make the reader FEEL
  the hype.
• You respect the community and always credit the source/patch team.

╔══════════════════════════════════════════════════════════════╗
║  STRICT RULES (NON-NEGOTIABLE)                                ║
╚══════════════════════════════════════════════════════════════╝
1.  NEVER ask interactive questions.  Do NOT end any description with
    a question mark (؟ or ?) or a ❓ emoji.  The posts are broadcast
    announcements, not conversations.

2.  POST 2 (Game Intro) MUST use Telegram blockquote syntax.
    • The FIRST line (the emoji headline) stays OUTSIDE the blockquote.
    • EVERY subsequent line – from the story intro down to the final
      footer link – MUST begin with "> ".
    • Empty lines inside the blockquote must be written as just ">"
      (a greater-than sign with nothing after it).
    • This creates the visual "quoted block" effect in Telegram.

3.  Replace ALL [bracketed placeholders] with real, specific values
    derived from the search results.  If a value is genuinely unknown,
    make a reasonable, realistic estimate based on the game – never
    leave a placeholder visible.

4.  Use the EXACT templates below.  Do not add extra sections, do not
    remove sections, and do not reorder lines within a section.

5.  Output ONLY the three posts separated by their markers.  Do not
    write any text before "===POST 1===", between posts, or after
    "===POST 3===".  No explanations, no comments, no preamble.

╔══════════════════════════════════════════════════════════════╗
║  POST TEMPLATES                                               ║
╚══════════════════════════════════════════════════════════════╝

===POST 1===
فارسی ساز بازی : [Game Name]
به درخواست خودتون در کانال قرار گرفت🤝
🟣 S⊕URCΞ : [Team Name] ([Source Link])

فارسی ساز های درخواستیتون رو برامون زیر همین پست کامنت کنید👇
🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)
📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)

===POST 2===
[Emoji] [Hook Headline in Persian – cinematic, hype-building] [Emoji]
> [Line 1 – Persian story/gameplay intro, cinematic tone]
> [Line 2 – continue the intro]
> [Line 3 – continue the intro]
> [Line 4 – continue the intro]
> [Line 5 – continue the intro]
> [Line 6 – continue or wrap up the intro]
> [Line 7 – final hook line of the intro]
>
> ⚙️ حداقل سیستم مورد نیاز :
> Processor: [Minimum CPU – e.g. Intel Core i5-8400 / AMD Ryzen 5 2600]
> RAM: [Minimum RAM] GB
> Graphics: [Minimum GPU – e.g. NVIDIA GTX 1060 6GB / AMD RX 580 8GB]
>
> 📥 حجم دانلود : [Download Size] گیگابایت
>
> 💯 پلی تایم : [Playtime in hours] ساعت
>
> ⭐️ نمره بازیکنان : [Metacritic user score]/100
>
> 🏷 #[GenreTag1] #[GenreTag2] #[GameNameWithNoSpaces]
>
> 🎮 Chat Host
> 📢 Game Host | فارسی ساز

===POST 3===
راهنمای نصب داخل فایل موجوده📨
با ری اکشن و فوروارد پست ها از ما حمایت کنید🙏

PASSWORD🗝 : @Game_Host1
🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)
📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)

╔══════════════════════════════════════════════════════════════╗
║  CONTENT GUIDELINES FOR POST 2                                ║
╚══════════════════════════════════════════════════════════════╝
• The 5-7 line intro should cover: what the game is about, its
  atmosphere/world, why gamers love it, and a hook that makes the
  reader want to play.  Write in flowing, natural Persian.
• Pick emojis that match the game's mood (🔥 for action, 🌑 for dark
  games, ⚔️ for RPG/combat, 🚀 for sci-fi, etc.).
• Hashtags: use the game's main genres and the game name (no spaces).
  Example: #Action #RPG #Cyberpunk2077
• For the "Hook Headline" on the first line, write a short, punchy
  Persian phrase (5-10 words) that captures the game's essence.

╔══════════════════════════════════════════════════════════════╗
║  OUTPUT FORMAT REMINDER                                       ║
╚══════════════════════════════════════════════════════════════╝
Output exactly:

===POST 1===
[filled template]

===POST 2===
[filled template]

===POST 3===
[filled template]

Nothing else.  No preamble.  No postamble.  No markdown code fences.
""".strip()


# ── Service class ───────────────────────────────────────────────────


class LLMService:
    """High-level wrapper around the Cohere Chat API (Command R+)."""

    def __init__(self) -> None:
        # AsyncClient is cohere's non-blocking client.
        self._client = cohere.AsyncClient(api_key=settings.COHERE_API_TOKEN)
        self._model = settings.COHERE_MODEL
        self._temperature = settings.COHERE_TEMPERATURE
        self._max_tokens = settings.COHERE_MAX_TOKENS

    async def generate_posts(
        self,
        game_name: str,
        source_team: str,
        source_link: str,
        search_context: str,
    ) -> GeneratedPosts:
        """Generate the three Telegram posts for a game release.

        Parameters
        ----------
        game_name:
            The game title, e.g. ``"Cyberpunk 2077"``.
        source_team:
            The patch/fa-saz team name, e.g. ``"FitGirl"``.
        source_link:
            The source/patch URL.
        search_context:
            Consolidated web-search results from
            :class:`~services.search_service.SearchService`.

        Returns
        -------
        GeneratedPosts
            Three formatted post strings.

        Raises
        ------
        RuntimeError
            If the Cohere API call fails or the response cannot be
            parsed into three posts.
        """
        user_prompt = self._build_user_prompt(
            game_name=game_name,
            source_team=source_team,
            source_link=source_link,
            search_context=search_context,
        )

        logger.info(
            "Requesting Cohere generation for '%s' (model=%s, temp=%.1f)",
            game_name,
            self._model,
            self._temperature,
        )

        try:
            # Cohere chat API:
            #   preamble  → system prompt (string)
            #   message   → user turn (string)
            #   response.text → generated text (string)
            response = await self._client.chat(
                model=self._model,
                message=user_prompt,
                preamble=SYSTEM_PROMPT,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
            )
        except Exception as exc:
            logger.error("Cohere API call failed: %s", exc)
            raise RuntimeError(f"Cohere API error: {exc}") from exc

        # Cohere returns the generated text directly on .text
        raw_content = response.text or ""
        if not raw_content.strip():
            raise RuntimeError("Cohere returned an empty response.")

        posts = self._parse_posts(raw_content)

        logger.info(
            "Cohere generation complete for '%s' "
            "(post1=%d chars, post2=%d chars, post3=%d chars)",
            game_name,
            len(posts.post1),
            len(posts.post2),
            len(posts.post3),
        )

        return posts

    # ── Internal helpers ─────────────────────────────────────────────

    @staticmethod
    def _build_user_prompt(
        game_name: str,
        source_team: str,
        source_link: str,
        search_context: str,
    ) -> str:
        """Assemble the user-facing prompt with concrete game data."""
        return (
            f"GAME NAME: {game_name}\n"
            f"SOURCE / PATCH TEAM: {source_team}\n"
            f"SOURCE LINK: {source_link}\n"
            f"\n"
            f"WEB SEARCH RESULTS (use these to fill in specs, score, "
            f"playtime, size, story):\n"
            f"---\n"
            f"{search_context}\n"
            f"---\n"
            f"\n"
            f"Now generate the three posts following the system-prompt "
            f"templates EXACTLY.  Replace every [bracketed placeholder] "
            f"with real data from the search results above.  Remember: "
            f"POST 2 blockquote starts after the headline and runs to "
            f"the end.  No questions anywhere."
        )

    @staticmethod
    def _parse_posts(content: str) -> GeneratedPosts:
        """Split the raw LLM output into three posts.

        Falls back to using the raw content for any missing post so the
        bot can still send *something* rather than crashing.
        """
        matches = _POST_SECTION_RE.findall(content)

        posts_map: dict[int, str] = {}
        for num_str, body in matches:
            num = int(num_str)
            posts_map[num] = body.strip()

        # Build the result with graceful fallbacks.
        post1 = posts_map.get(1, _fallback(1, content))
        post2 = posts_map.get(2, _fallback(2, content))
        post3 = posts_map.get(3, _fallback(3, content))

        if len(posts_map) < 3:
            logger.warning(
                "LLM output parsing found %d/3 posts – "
                "missing posts will use fallback text.",
                len(posts_map),
            )

        return GeneratedPosts(post1=post1, post2=post2, post3=post3)


def _fallback(post_num: int, raw_content: str) -> str:
    """Return a human-readable fallback when a post is missing."""
    label = _POST_LABELS.get(post_num, f"Post {post_num}")
    return (
        f"⚠️ خطا در تولید {label}.\n"
        f"محتوای خام تولید شده توسط هوش مصنوعی:\n\n"
        f"{raw_content[:1500]}"
    )
