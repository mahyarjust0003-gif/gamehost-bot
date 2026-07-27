"""
handlers/admin.py
=================
Telegram command & message handlers for Mahyar's Game Host bot.

All handlers in this router are gated by :class:`AdminGuardMiddleware`
(registered in ``main.py``), so only users listed in ``ADMIN_IDS``
can interact with the bot.

NEW SIMPLIFIED FLOW (formatting-only mode)
------------------------------------------
The bot no longer calls any LLM or web-search API.  It's now a **fast
formatter**:

1.  ``/post Game | Team | Link``  →  generates **POST 1** (Poster &
    Source) instantly from a template.  No waiting, no API calls.

2.  Any **plain text message** (no command)  →  formatted as **POST 2**
    (Game Intro with blockquote).  Mahyar pastes the raw intro text he
    got from a separate, more capable AI, and the bot wraps it in the
    correct ``> `` blockquote structure automatically.

3.  ``/file``  →  generates **POST 3** (File & Password) — a static
    template that's always the same.

4.  ``/start``, ``/help``  →  welcome / usage guide.

This makes the bot **instant** — no more 30-second waits for LLM
generation.  Mahyar controls the content quality by choosing which AI
generates the intro text.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

try:
    # CopyTextButton was added in Bot API 7.4 / aiogram 3.7+
    from aiogram.types import CopyTextButton

    _HAS_COPY_TEXT = True
except ImportError:  # pragma: no cover
    _HAS_COPY_TEXT = False

from config import settings
from utils.formatter import (
    build_post1,
    build_post3,
    format_intro_post,
    format_post_html,
    sanitize_raw_for_copy,
)

logger = logging.getLogger(__name__)

router = Router(name="admin")


# ── Welcome & help text ──────────────────────────────────────────────

_WELCOME_TEXT = (
    "سلام +☲‌ MAHYAR عزیز 👋\n\n"
    "به ربات <b>فرمت‌بندی کانال Game Host | فارسی ساز</b> خوش اومدی.\n\n"
    "📡 <b>سرعته:** بدون هوش مصنوعی، فقط فرمت‌بندی!</b>\n\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "📌 <b>پست ۱ (پوستر):</b>\n"
    "<code>/post نام بازی | تیم | لینک</code>\n\n"
    "📌 <b>پست ۲ (معرفی):</b>\n"
    "متن خام رو همینجا بفرست → ربات با blockquote فرمتش می‌کنه\n\n"
    "📌 <b>پست ۳ (فایل و رمز):</b>\n"
    "<code>/file</code>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "📖 راهنما: <code>/help</code>"
)

_HELP_TEXT = (
    "<b>📖 راهنمای ربات فرمت‌بندی</b>\n\n"
    "این ربات <b>سریع</b> هست — بدون هوش مصنوعی، فقط قالب‌بندی.\n\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "🔵 <b>پست ۱ — پوستر و منبع</b>\n"
    "دستور:\n"
    "<code>/post نام بازی | تیم | لینک</code>\n\n"
    "<i>مثال:</i>\n"
    "<code>/post Cyberpunk 2077 | FitGirl | https://example.com</code>\n\n"
    "<i>بدون لینک:</i>\n"
    "<code>/post Cyberpunk 2077 | FitGirl</code>\n\n"
    "<i>بدون تیم:</i>\n"
    "<code>/post Cyberpunk 2077</code>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "🟢 <b>پست ۲ — معرفی بازی</b>\n"
    "متن خام بازی رو (که از هوش مصنوعی دیگه گرفتی) همینجا بفرست.\n"
    "ربات خودکار:\n"
    "  • خط اول رو تیتر می‌کنه (بیرون blockquote)\n"
    "  • بقیه خطوط رو داخل blockquote می‌ذاره\n"
    "  • فوتر استاندارد اضافه می‌کنه\n\n"
    "<i>مثال متن خام:</i>\n"
    "<code>🔥 سیبرپانک ۲۰۷۷\nسیستم مورد نیاز:\nCPU: i5\nRAM: 8GB</code>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "🟣 <b>پست ۳ — فایل و رمز</b>\n"
    "دستور:\n"
    "<code>/file</code>\n"
    "━━━━━━━━━━━━━━━━━━━━\n"
    "💡 <b>نکته:</b> هر پست یه دکمه‌ی <b>📋 کپی</b> داره.\n"
    "باهاش متن خام رو کپی کن و توی کانال پیست کن."
)


# ── Command handlers ─────────────────────────────────────────────────


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    """Handle /start – show welcome message."""
    await message.answer(_WELCOME_TEXT)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Handle /help – show usage guide."""
    await message.answer(_HELP_TEXT)


@router.message(Command("file"))
async def cmd_file(message: Message) -> None:
    """Handle /file – generate POST 3 (File & Password)."""
    post3 = build_post3()
    keyboard = _build_copy_keyboard("پست ۳", post3)
    await message.answer(format_post_html(post3), reply_markup=keyboard)


@router.message(Command("post"))
async def cmd_post(message: Message) -> None:
    """Handle /post – generate POST 1 (Poster & Source) instantly.

    Usage::

        /post Game Name | Team | Link
        /post Game Name | Team
        /post Game Name

    No LLM, no web search — just template filling.  Instant! ⚡
    """
    raw_args = message.text or ""
    args = raw_args[len("/post"):].strip()

    if not args:
        await message.answer(
            "⚠️ فرمت صحیح:\n"
            "<code>/post نام بازی | تیم | لینک</code>\n\n"
            "<i>مثال:</i>\n"
            "<code>/post Cyberpunk 2077 | FitGirl | https://example.com</code>"
        )
        return

    game_name, source_team, source_link = parse_one_shot_args(args)

    if not game_name:
        await message.answer("⚠️ نام بازی نمی‌تونه خالی باشه.")
        return

    # Build POST 1 instantly — no waiting!
    post1 = build_post1(
        game_name=game_name,
        source_team=source_team,
        source_link=source_link,
    )

    keyboard = _build_copy_keyboard("پست ۱", post1)
    await message.answer(format_post_html(post1), reply_markup=keyboard)


# ── Plain text → POST 2 (formatting) ─────────────────────────────────


@router.message(F.text, ~F.text.startswith("/"))
async def format_text_as_post2(message: Message) -> None:
    """Any plain text (not a command) → format as POST 2.

    Mahyar pastes the raw game-intro text he got from another AI, and
    the bot wraps it in the correct blockquote structure.
    """
    raw_text = message.text or ""
    if not raw_text.strip():
        await message.answer("⚠️ متن خالی است.")
        return

    # Format the text as POST 2.
    post2 = format_intro_post(raw_text)

    if not post2:
        await message.answer("⚠️ نتونستم متن رو فرمت کنم. دوباره تلاش کن.")
        return

    keyboard = _build_copy_keyboard("پست ۲", post2)
    await message.answer(format_post_html(post2), reply_markup=keyboard)


# ── Catch-all for unrecognized commands ──────────────────────────────


@router.message(F.text.startswith("/"))
async def catch_all_command(message: Message) -> None:
    """Handle unrecognized commands."""
    await message.answer(
        "❓ دستور شناخته نشد.\n\n"
        "📖 راهنما: <code>/help</code>"
    )


# ── Parsing helpers ──────────────────────────────────────────────────


def parse_one_shot_args(args: str) -> tuple[str, str, str]:
    """Parse ``/post Game | Team | Link`` one-shot arguments.

    Returns a ``(game_name, source_team, source_link)`` tuple.  Missing
    fields default to empty strings.
    """
    parts = [p.strip() for p in args.split("|")]
    game_name = parts[0] if len(parts) > 0 else ""
    source_team = parts[1] if len(parts) > 1 else ""
    source_link = parts[2] if len(parts) > 2 else ""

    # If the team field itself contains "Team (link)", split it.
    if source_team and not source_link:
        team, link = parse_source_info(source_team)
        source_team, source_link = team, link

    return game_name, source_team, source_link


def parse_source_info(text: str) -> tuple[str, str]:
    """Parse source info from various natural formats.

    Accepted formats::

        Team Name (https://link.com)
        Team Name
        https://link.com  (link only → team becomes empty)

    Returns ``(team_name, source_link)``.
    """
    text = text.strip()

    # "Team (https://link)" format
    match = re.match(r"^(.+?)\s*\((https?://[^\s)]+)\)\s*$", text)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    # Just a URL → team unknown
    if re.match(r"https?://", text):
        return "", text

    # Just a team name
    return text, ""


# ── Keyboard builders ────────────────────────────────────────────────


def _build_copy_keyboard(label: str, raw_text: str) -> InlineKeyboardMarkup:
    """Build an inline keyboard with a copy-to-clipboard button."""
    clean_text = sanitize_raw_for_copy(raw_text)

    if _HAS_COPY_TEXT:
        button = InlineKeyboardButton(
            text=f"📋 کپی {label}",
            copy_text=CopyTextButton(text=clean_text),
        )
    else:
        # Fallback for older aiogram: no-op button (copy not supported).
        button = InlineKeyboardButton(
            text=f"📋 {label}",
            callback_data="copy_unavailable",
        )

    return InlineKeyboardMarkup(inline_keyboard=[[button]])
