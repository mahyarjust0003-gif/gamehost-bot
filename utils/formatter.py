"""
utils/formatter.py
==================
Helper functions that sanitize raw text and ensure it renders
correctly in Telegram with HTML parse mode.

The formatter's main jobs are:
1.  Convert Markdown-style blockquotes (``> ``) into ``<blockquote>`` tags.
2.  Convert ``[text](url)`` links AND bare URLs into ``<a>`` tags.
3.  Escape HTML special characters in user-visible text while leaving
    URLs and allowed HTML tags (<b>, <i>, <code>, etc.) untouched.
"""

from __future__ import annotations

import html
import re
from typing import List

# ── Regex patterns ───────────────────────────────────────────────────

_LINK_RE: re.Pattern[str] = re.compile(
    r"\[([^\]]+)\]\((https?://[^\s)]+)\)"
)

# Bare URLs (http/https) NOT already inside an <a> tag's href attribute.
_URL_RE: re.Pattern[str] = re.compile(
    r'(?<!href=")(?<!")https?://[^\s<>"\')]+'
)

# A line that starts with "> " or is just ">".
_BLOCKQUOTE_LINE_RE: re.Pattern[str] = re.compile(r"^[ \t]*>(\s(.*))?$")

# Allowed HTML tags that should be preserved (not escaped).
_ALLOWED_TAG_RE: re.Pattern[str] = re.compile(
    r"</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|tg-spoiler|blockquote)(?:\s[^>]*)?>",
    re.IGNORECASE,
)

_PLACEHOLDER = "__TG_PROTECTED_{idx}__"


# ── Public API ───────────────────────────────────────────────────────


def format_post_html(raw_text: str) -> str:
    """Convert raw post text into Telegram-HTML-safe markup."""
    lines = raw_text.split("\n")
    output: List[str] = []
    _in_blockquote = False

    for line in lines:
        match = _BLOCKQUOTE_LINE_RE.match(line)
        if match:
            content = match.group(2) or ""
            if not _in_blockquote:
                output.append("<blockquote>")
                _in_blockquote = True
            output.append(_process_inline(content))
        else:
            if _in_blockquote:
                output.append("</blockquote>")
                _in_blockquote = False
            output.append(_process_inline(line))

    if _in_blockquote:
        output.append("</blockquote>")

    return "\n".join(output)


def sanitize_raw_for_copy(raw_text: str) -> str:
    """Clean raw post text for the copy-to-clipboard button."""
    lines = raw_text.split("\n")
    cleaned = [line.rstrip() if line.strip() else line for line in lines]
    return "\n".join(cleaned).strip()


def truncate_for_preview(text: str, max_chars: int = 200) -> str:
    """Return a short preview of *text*."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"


# ── POST 1 & POST 3 templates ────────────────────────────────────────

_CHAT_HOST_LINE = "🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)"
_GAME_HOST_LINE = "📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)"


def build_post1(game_name: str, source_team: str, source_link: str) -> str:
    """Build POST 1 (Poster & Source) — no LLM needed.

    Uses <b> for the title (protected by _process_inline).
    """
    # Escape user input that goes into the template
    safe_game = html.escape(game_name, quote=False)
    safe_team = html.escape(source_team, quote=False)

    if source_link:
        source_line = f"🟣 S⊕URCΞ : {safe_team} ({source_link})"
    elif safe_team:
        source_line = f"🟣 S⊕URCΞ : {safe_team}"
    else:
        source_line = "🟣 S⊕URCΞ : نامشخص"

    return (
        f"<b>🎮 {safe_game}</b>\n"
        f"به درخواست خودتون در کانال قرار گرفت 🤝\n"
        f"\n"
        f"{source_line}\n"
        f"\n"
        f"💬 فارسی ساز های درخواستیتون رو برامون زیر همین پست کامنت کنید 👇\n"
        f"{_CHAT_HOST_LINE}\n"
        f"{_GAME_HOST_LINE}"
    )


def build_post3() -> str:
    """Build POST 3 (File & Password) — static template."""
    return (
        "<b>📁 فایل و رمز</b>\n"
        "راهنمای نصب داخل فایل موجوده 📨\n"
        "با ری‌اکشن و فوروارد پست‌ها از ما حمایت کنید 🙏\n"
        "\n"
        "<b>PASSWORD 🗝</b> : @Game_Host1\n"
        f"{_CHAT_HOST_LINE}\n"
        f"{_GAME_HOST_LINE}"
    )


def format_intro_post(raw_text: str) -> str:
    """Format raw text (from any AI) as POST 2 with blockquote styling.

    * First non-empty line = headline (outside blockquote, bold).
    * Every subsequent line gets ``> `` prefix → blockquote.
    * Standard footer appended if not already present.
    """
    if not raw_text or not raw_text.strip():
        return ""

    raw_lines = raw_text.strip().split("\n")

    # Find first non-empty line → headline
    headline_idx = 0
    for i, line in enumerate(raw_lines):
        if line.strip():
            headline_idx = i
            break

    headline = raw_lines[headline_idx].strip()
    body_lines = [line.strip() for line in raw_lines[headline_idx + 1:]]

    # Build formatted post
    result: List[str] = [f"<b>{headline}</b>"]

    for line in body_lines:
        if line:
            result.append(f"> {line}")
        else:
            result.append(">")

    # Check for existing footer
    combined_lower = " ".join(body_lines).lower()
    has_footer = ("chat host" in combined_lower) or ("game host" in combined_lower)

    if not has_footer:
        if result and result[-1] != ">":
            result.append(">")
        result.append("> 🎮 Chat Host")
        result.append("> 📢 Game Host | فارسی ساز")

    return "\n".join(result)


# ── Internal helpers ─────────────────────────────────────────────────


def _process_inline(text: str) -> str:
    """Process a single line of inline content.

    Steps (order matters!):
      1. Convert ``[text](url)`` → ``<a href="url">text</a>``.
      2. Convert bare URLs → ``<a href="url">url</a>``.
      3. Protect ``<a>`` tags AND allowed HTML tags (<b>, <i>, ...).
      4. Escape remaining HTML entities.
      5. Restore protected fragments.
    """
    # 1. Markdown links → HTML <a> tags
    text = _LINK_RE.sub(_link_to_html, text)

    # 2. Bare URLs → <a> tags (NEW! makes URLs clickable)
    text = _URL_RE.sub(_url_to_link, text)

    # 3. Protect <a>...</a> tags AND allowed HTML tags from escaping
    protected: List[str] = []

    def _protect(match: re.Match) -> str:
        protected.append(match.group(0))
        return _PLACEHOLDER.format(idx=len(protected) - 1)

    text = re.sub(r'<a\s+href="[^"]+">[^<]*</a>', _protect, text)
    text = _ALLOWED_TAG_RE.sub(_protect, text)

    # 4. Escape everything else
    text = html.escape(text, quote=False)

    # 5. Restore protected fragments
    for idx, fragment in enumerate(protected):
        text = text.replace(_PLACEHOLDER.format(idx=idx), fragment)

    return text


def _link_to_html(match: re.Match) -> str:
    """Replacer for ``[text](url)`` → ``<a>`` element."""
    link_text = html.escape(match.group(1), quote=False)
    url = html.escape(match.group(2), quote=True)
    return f'<a href="{url}">{link_text}</a>'


def _url_to_link(match: re.Match) -> str:
    """Replacer for bare URLs → ``<a>`` element (clickable link)."""
    url = match.group(0)
    safe_url = html.escape(url, quote=True)
    return f'<a href="{safe_url}">{safe_url}</a>'