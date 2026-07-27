"""
utils/formatter.py
==================
Helper functions for formatting Telegram posts with HTML parse mode.

STYLE: Each section wrapped in « ... » AND inside its own <blockquote>.
- Title: bold, outside blockquote
- Each section: <blockquote>« text »</blockquote> (separate block per section)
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
    for line in lines:
        output.append(_process_inline(line))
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
    """Build POST 1 (Poster & Source) — clean, simple."""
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
    """Format raw text as POST 2 — EACH section in its OWN <blockquote> + « ».

    Style (matches reference image):
      - First section = HEADLINE (bold, outside blockquote)
      - Each subsequent section = wrapped in « ... » AND inside its own
        separate <blockquote>...</blockquote> block.
      - Footer also in its own <blockquote> + « ».

    Example output structure::

        <b>💣 Title</b>

        <blockquote>« section 1 text »</blockquote>

        <blockquote>« ⚙️ section 2 line 1
        line 2 »</blockquote>

        <blockquote>« 📥 section 3 »</blockquote>

        <blockquote>« 🎮 Chat Host
        📢 Game Host | فارسی ساز »</blockquote>
    """
    if not raw_text or not raw_text.strip():
        return ""

    raw_lines = raw_text.strip().split("\n")

    # ── Step 1: group lines into sections (paragraphs separated by empty lines) ──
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

    result.append(f"<b>{_process_inline(headline_lines[0])}</b>")
    for line in headline_lines[1:]:
        result.append(_process_inline(line))

    # ── Step 3: each subsequent section → its own <blockquote> with « » ──
    for section in sections[1:]:
        # Build the inner content with « at start and » at end
        inner_lines = [_process_inline(line) for line in section]

        if len(inner_lines) == 1:
            # Single-line: <blockquote>« text »</blockquote>
            result.append(f"<blockquote>« {inner_lines[0]} »</blockquote>")
        else:
            # Multi-line: « on first line, » on last line, all inside one blockquote
            block_lines = [f"« {inner_lines[0]}"]
            block_lines.extend(inner_lines[1:-1])
            block_lines.append(f"{inner_lines[-1]} »")
            block_content = "\n".join(block_lines)
            result.append(f"<blockquote>{block_content}</blockquote>")

    # ── Step 4: footer in its own <blockquote> + « » ──
    full_text_lower = raw_text.lower()
    has_footer = ("chat host" in full_text_lower) or ("game host" in full_text_lower)

    if not has_footer:
        footer_lines = [
            "🎮 Chat Host",
            "📢 Game Host | فارسی ساز",
        ]
        footer_inner = "\n".join(footer_lines)
        result.append(f"<blockquote>« {footer_inner} »</blockquote>")

    return "\n".join(result)


# ── Internal helpers ─────────────────────────────────────────────────


def _process_inline(text: str) -> str:
    """Process a single line of inline content."""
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