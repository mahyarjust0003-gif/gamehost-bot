"""
utils/formatter.py
==================
Helper functions for formatting Telegram posts with HTML parse mode.

KEY RULES:
- Each "section" (paragraph separated by empty lines) gets its OWN
  <blockquote> block — NOT one giant blockquote.
- First section = headline (bold, outside blockquote).
- URLs are clickable <a> tags.
- HTML special chars are escaped except in allowed tags.
"""

from __future__ import annotations

import html
import re
from typing import List

# ── Regex patterns ───────────────────────────────────────────────────

_LINK_RE: re.Pattern[str] = re.compile(
    r"\[([^\]]+)\]\((https?://[^\s)]+)\)"
)
_URL_RE: re.Pattern[str] = re.compile(
    r'(?<!href=")(?<!")https?://[^\s<>"\')]+'
)
_BLOCKQUOTE_LINE_RE: re.Pattern[str] = re.compile(r"^[ \t]*>(\s(.*))?$")
_ALLOWED_TAG_RE: re.Pattern[str] = re.compile(
    r"</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|tg-spoiler|blockquote)(?:\s[^>]*)?>",
    re.IGNORECASE,
)
_PLACEHOLDER = "__TG_PROTECTED_{idx}__"


# ── Public API ───────────────────────────────────────────────────────


def format_post_html(raw_text: str) -> str:
    """Convert raw post text into Telegram-HTML-safe markup.

    Handles ``> `` blockquote markers if present in the raw text.
    For section-based blockquotes (POST 2), use format_intro_post().
    """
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
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"


# ── POST 1 & POST 3 templates ────────────────────────────────────────

_CHAT_HOST_LINE = "🎮 𝑪𝒉𝒂𝒕 𝑯𝒐𝒔𝒕 (https://t.me/Chat_Host1)"
_GAME_HOST_LINE = "📢 𝑮𝒂𝒎𝒆 𝑯𝒐𝒔𝒕 | فارسی ساز (https://t.me/Game_host1)"


def build_post1(game_name: str, source_team: str, source_link: str) -> str:
    """Build POST 1 (Poster & Source) — clean, simple, pasteable.

    Structure:
      - Bold game title (headline)
      - Short request note
      - Source line with clickable link
      - Comment prompt
      - Footer with clickable channel links
    """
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
    """Format raw text as POST 2 — EACH SECTION in its OWN blockquote.

    How it works:
      1. Split text into "sections" — groups of consecutive non-empty
         lines separated by empty lines.
      2. First section = HEADLINE (bold, outside blockquote).
      3. Each subsequent section = its OWN separate <blockquote> block.
      4. Footer appended at the end (outside blockquote).

    Example input::

        The First Berserker: KHAZAN

        یک بازی اکشن نقش‌آفرینی خشن
        توسعه‌یافته توسط Neowiz

        ⚙️ سیستم مورد نیاز:
        CPU: i5
        RAM: 8GB

        📷 حجم: 30GB

    Example output structure::

        <b>The First Berserker: KHAZAN</b>

        <blockquote>
        یک بازی اکشن نقش‌آفرینی خشن
        توسعه‌یافته توسط Neowiz
        </blockquote>

        <blockquote>
        ⚙️ سیستم مورد نیاز:
        CPU: i5
        RAM: 8GB
        </blockquote>

        <blockquote>
        📷 حجم: 30GB
        </blockquote>
    """
    if not raw_text or not raw_text.strip():
        return ""

    raw_lines = raw_text.strip().split("\n")

    # ── Step 1: group lines into sections (paragraphs) ──
    sections: List[List[str]] = []
    current: List[str] = []
    for line in raw_lines:
        if line.strip():
            current.append(line.strip())
        else:
            if current:
                sections.append(current)
                current = []
    if current:
        sections.append(current)

    if not sections:
        return ""

    # ── Step 2: first section = headline (bold, outside blockquote) ──
    headline_lines = sections[0]
    result: List[str] = []

    # First line of headline = bold title
    result.append(f"<b>{headline_lines[0]}</b>")
    # Remaining lines of headline = plain (still outside blockquote)
    for line in headline_lines[1:]:
        result.append(_process_inline(line))

    # ── Step 3: each subsequent section = its own blockquote ──
    for section in sections[1:]:
        result.append("")  # blank line before each blockquote for spacing
        result.append("<blockquote>")
        for line in section:
            result.append(_process_inline(line))
        result.append("</blockquote>")

    # ── Step 4: footer (outside blockquote) ──
    # Check if footer already present in the text
    full_text_lower = raw_text.lower()
    has_footer = ("chat host" in full_text_lower) or ("game host" in full_text_lower)

    if not has_footer:
        result.append("")
        result.append("🎮 Chat Host")
        result.append("📢 Game Host | فارسی ساز")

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
    text = _LINK_RE.sub(_link_to_html, text)
    text = _URL_RE.sub(_url_to_link, text)

    protected: List[str] = []

    def _protect(match: re.Match) -> str:
        protected.append(match.group(0))
        return _PLACEHOLDER.format(idx=len(protected) - 1)

    text = re.sub(r'<a\s+href="[^"]+">[^<]*</a>', _protect, text)
    text = _ALLOWED_TAG_RE.sub(_protect, text)

    text = html.escape(text, quote=False)

    for idx, fragment in enumerate(protected):
        text = text.replace(_PLACEHOLDER.format(idx=idx), fragment)

    return text


def _link_to_html(match: re.Match) -> str:
    link_text = html.escape(match.group(1), quote=False)
    url = html.escape(match.group(2), quote=True)
    return f'<a href="{url}">{link_text}</a>'


def _url_to_link(match: re.Match) -> str:
    url = match.group(0)
    safe_url = html.escape(url, quote=True)
    return f'<a href="{safe_url}">{safe_url}</a>'