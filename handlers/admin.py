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
    (Game Intro with blockquote).

3.  ``/file``  →  generates **POST 3** (File & Password).

4.  ``/start``, ``/help``  →  welcome / usage guide.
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


# ── Safe send helper ─────────────────────────────────────────────────


async def _safe_send(message: Message, html_text: str, label: str) -> None:
    """Send a message with copy keyboard, fallback to no-keyboard on error.

    IMPORTANT: parse_mode="HTML" is required for <blockquote>, <b>, <i>,
    <code> tags to render.  Without it, Telegram shows raw text.
    """
    keyboard = _build_copy_keyboard(label, html_text)
    try:
        await message.answer(
            format_post_html(html_text),
            reply_markup=keyboard,
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"Send with keyboard failed ({label}): {e!r}")
        try:
            await message.answer(
                format_post_html(html_text),
                parse_mode="HTML",
            )
        except Exception as e2:
            logger.error(f"Send without keyboard also failed ({label}): {e2!r}")
            # Last resort: send raw text without any parsing
            try:
                plain = re.sub(r"<[^>]+>", "", html_text)
                await message.answer(plain[:4000])
            except Exception:
                await message.answer("⚠️ خطا در نمایش پست. لاگ رو چک کن.")


# ── Command handlers ─────────────────────────────────────────────────


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    """Handle /start – show welcome message."""
    await message.answer(_WELCOME_TEXT, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Handle /help – show usage guide."""
    await message.answer(_HELP_TEXT, parse_mode="HTML")


@router.message(Command("file"))
async def cmd_file(message: Message) -> None:
    """Handle /file – generate POST 3 (File & Password)."""
    post3 = build_post3()
    await _safe_send(message, post3, "پست ۳")


@router.message(Command("post"))
async def cmd_post(message: Message) -> None:
    """Handle /post – generate POST 1 (Poster & Source) instantly."""
    raw_args = message.text or ""
    args = raw_args[len("/post"):].strip()

    if not args:
        await message.answer(
            "⚠️ فرمت صحیح:\n"
            "<code>/post نام بازی | تیم | لینک</code>\n\n"
            "<i>مثال:</i>\n"
            "<code>/post Cyberpunk 2077 | FitGirl | https://example.com</code>",
            parse_mode="HTML",
        )
        return

    game_name, source_team, source_link = parse_one_shot_args(args)

    if not game_name:
        await message.answer("⚠️ نام بازی نمی‌تونه خالی باشه.", parse_mode="HTML")
        return

    post1 = build_post1(
        game_name=game_name,
        source_team=source_team,
        source_link=source_link,
    )

    await _safe_send(message, post1, "پست ۱")


# ── Plain text → POST 2 (formatting) ─────────────────────────────────


@router.message(F.text, ~F.text.startswith("/"))
async def format_text_as_post2(message: Message) -> None:
    """Any plain text (not a command) → format as POST 2."""
    raw_text = message.text or ""
    if not raw_text.strip():
        await message.answer("⚠️ متن خالی است.", parse_mode="HTML")
        return

    post2 = format_intro_post(raw_text)

    if not post2:
        await message.answer(
            "⚠️ نتونستم متن رو فرمت کنم. دوباره تلاش کن.",
            parse_mode="HTML",
        )
        return

    await _safe_send(message, post2, "پست ۲")


# ── Callback handlers ────────────────────────────────────────────────


@router.callback_query(F.data == "copy_unavailable")
async def cq_copy_unavailable(query: CallbackQuery) -> None:
    """Handle clicks on the fallback (non-copy) button."""
    await query.answer(
        text="کپی خودکار در دسترس نیست.\nمتن رو به‌صورت دستی انتخاب و کپی کن.",
        show_alert=True,
    )


# ── Catch-all for unrecognized commands ──────────────────────────────


@router.message(F.text.startswith("/"))
async def catch_all_command(message: Message) -> None:
    """Handle unrecognized commands."""
    await message.answer(
        "❓ دستور شناخته نشد.\n\n📖 راهنما: <code>/help</code>",
        parse_mode="HTML",
    )


# ── Parsing helpers ──────────────────────────────────────────────────


def parse_one_shot_args(args: str) -> tuple[str, str, str]:
    """Parse ``/post Game | Team | Link`` one-shot arguments."""
    parts = [p.strip() for p in args.split("|")]
    game_name = parts[0] if len(parts) > 0 else ""
    source_team = parts[1] if len(parts) > 1 else ""
    source_link = parts[2] if len(parts) > 2 else ""

    if source_team and not source_link:
        team, link = parse_source_info(source_team)
        source_team, source_link = team, link

    return game_name, source_team, source_link


def parse_source_info(text: str) -> tuple[str, str]:
    """Parse source info from various natural formats."""
    text = text.strip()

    match = re.match(r"^(.+?)\s*\((https?://[^\s)]+)\)\s*$", text)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    if re.match(r"https?://", text):
        return "", text

    return text, ""


# ── Keyboard builders ────────────────────────────────────────────────


_COPY_TEXT_MAX_LEN = 256


def _build_copy_keyboard(label: str, raw_text: str) -> InlineKeyboardMarkup:
    """Build an inline keyboard with a copy-to-clipboard button."""
    clean_text = sanitize_raw_for_copy(raw_text)

    # Strip any remaining HTML tags
    clean_text = re.sub(r"<[^>]+>", "", clean_text)

    # Decode common HTML entities
    clean_text = (
        clean_text
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&nbsp;", " ")
    )

    # Collapse runs of whitespace
    clean_text = re.sub(r"\s+", " ", clean_text).strip()

    # Truncate to Telegram's 256-char limit
    if len(clean_text) > _COPY_TEXT_MAX_LEN:
        clean_text = clean_text[: _COPY_TEXT_MAX_LEN - 3] + "..."

    if not clean_text or not _HAS_COPY_TEXT:
        button = InlineKeyboardButton(
            text=f"📋 {label}",
            callback_data="copy_unavailable",
        )
        return InlineKeyboardMarkup(inline_keyboard=[[button]])

    try:
        button = InlineKeyboardButton(
            text=f"📋 کپی {label}",
            copy_text=CopyTextButton(text=clean_text),
        )
    except Exception:
        button = InlineKeyboardButton(
            text=f"📋 {label}",
            callback_data="copy_unavailable",
        )

    return InlineKeyboardMarkup(inline_keyboard=[[button]])