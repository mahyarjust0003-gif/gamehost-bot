"""
handlers/admin.py
=================
Telegram command & message handlers for Mahyar's Game Host bot.

All handlers in this router are gated by :class:`AdminGuardMiddleware`
(registered in ``main.py``), so only users listed in ``ADMIN_IDS``
can interact with the bot.

Interaction flow
----------------
1.  ``/start``          →  welcome message + quick help.
2.  ``/post``           →  begins the interactive posting wizard (FSM).
3.  ``/post <args>``    →  one-shot mode (skips the wizard).
4.  Text messages       →  interpreted according to the current FSM state.
5.  ``/cancel``         →  aborts the wizard at any point.
6.  Inline buttons      →  copy a post to clipboard / publish to channel.

The wizard uses aiogram's FSM (MemoryStorage) with two states:

    PostStates.waiting_for_game_name
    PostStates.waiting_for_source_info

Generated posts are cached in a simple in-memory dict keyed by user ID
so the "publish" callback can retrieve them without re-running the LLM.
For a multi-admin production deployment, swap this for Redis or a DB.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Dict, Optional

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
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
from services.llm_service import GeneratedPosts, LLMService
from services.search_service import SearchService
from utils.formatter import format_post_html, sanitize_raw_for_copy

logger = logging.getLogger(__name__)

router = Router(name="admin")

# ── FSM states ───────────────────────────────────────────────────────


class PostStates(StatesGroup):
    """Wizard states for the interactive posting flow."""

    waiting_for_game_name = State()
    waiting_for_source_info = State()


# ── In-memory post cache (per user) ──────────────────────────────────

_post_cache: Dict[int, GeneratedPosts] = {}

# ── Service instances (instantiated once, reused) ────────────────────

_search_service = SearchService()
_llm_service = LLMService()

# ── Unicode art / constants ──────────────────────────────────────────

_WELCOME_TEXT = (
    "سلام +☲‌ MAHYAR عزیز 👋\n\n"
    "به ربات مدیریت کانال <b>Game Host | فارسی ساز</b> خوش اومدی.\n\n"
    "📥 برای ساخت پست جدید، دستور <code>/post</code> رو بفرست.\n"
    "📋 راهنمای کامل: <code>/help</code>\n"
    "❌ لغو عملیات: <code>/cancel</code>"
)

_HELP_TEXT = (
    "<b>📖 راهنمای ربات</b>\n\n"
    "<b>/start</b> – پیام خوش‌آمد\n"
    "<b>/post</b> – شروع ویزارد ساخت پست (مرحله‌به‌مرحله)\n"
    "<b>/post نام بازی | تیم | لینک</b> – ساخت سریع در یک پیام\n"
    "<b>/cancel</b> – لغو عملیات جاری\n\n"
    "<b>فرمت منبع:</b>\n"
    "<code>نام تیم | https://link.com</code>\n"
    "<code>نام تیم (https://link.com)</code>\n"
    "<code>نام تیم</code> (بدون لینک)\n"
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


@router.message(Command("cancel"), StateFilter("*"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    """Handle /cancel – abort the current wizard."""
    current = await state.get_state()
    if current is None:
        await message.answer("عملیات فعالی برای لغو وجود ندارد. ✅")
        return
    await state.clear()
    await message.answer("❌ عملیات لغو شد. برای شروع جدید /post رو بفرست.")


@router.message(Command("post"))
async def cmd_post(message: Message, state: FSMContext) -> None:
    """Handle /post – start the posting wizard or one-shot mode.

    Supports two invocation styles:

    * Interactive (no args)::

          /post

      Bot asks for the game name, then source info, then generates.

    * One-shot (with args)::

          /post Cyberpunk 2077 | FitGirl | https://fitgirl.repacks.com/cp2077

      Bot skips the wizard and generates immediately.
    """
    # Strip the "/post" prefix and any leading whitespace.
    raw_args = message.text or ""
    args = raw_args[len("/post"):].strip()

    if args:
        # ── One-shot mode ──
        game_name, source_team, source_link = parse_one_shot_args(args)
        if not game_name:
            await message.answer(
                "⚠️ فرمت صحیح:\n"
                "<code>/post نام بازی | تیم | لینک</code>"
            )
            return
        await _run_generation(message, game_name, source_team, source_link)
        return

    # ── Interactive wizard ──
    await state.clear()
    await state.set_state(PostStates.waiting_for_game_name)
    await message.answer(
        "🎮 <b>ویزارد ساخت پست</b>\n\n"
        "نام بازی رو وارد کن:\n\n"
        "<i>مثال: Cyberpunk 2077</i>\n\n"
        "<i>برای لغو: /cancel</i>"
    )


# ── FSM message handlers ─────────────────────────────────────────────


@router.message(PostStates.waiting_for_game_name, F.text)
async def process_game_name(message: Message, state: FSMContext) -> None:
    """Receive the game name and ask for source info."""
    game_name = (message.text or "").strip()
    if not game_name:
        await message.answer("⚠️ نام بازی نمی‌تونه خالی باشه. دوباره وارد کن:")
        return

    await state.update_data(game_name=game_name)
    await state.set_state(PostStates.waiting_for_source_info)
    await message.answer(
        f"✅ بازی: <b>{_escape_html(game_name)}</b>\n\n"
        "حالا اطلاعات منبع رو وارد کن:\n\n"
        "<b>فرمت‌های مجاز:</b>\n"
        "<code>نام تیم | https://link.com</code>\n"
        "<code>نام تیم (https://link.com)</code>\n"
        "<code>نام تیم</code> ← بدون لینک\n\n"
        "<i>برای لغو: /cancel</i>"
    )


@router.message(PostStates.waiting_for_source_info, F.text)
async def process_source_info(message: Message, state: FSMContext) -> None:
    """Receive source info, parse it, and kick off generation."""
    raw_input = (message.text or "").strip()
    if not raw_input:
        await message.answer("⚠️ ورودی خالی است. دوباره تلاش کن یا /cancel بزن.")
        return

    source_team, source_link = parse_source_info(raw_input)

    data = await state.get_data()
    game_name = data.get("game_name", "")
    await state.clear()

    await _run_generation(message, game_name, source_team, source_link)


# ── Callback handlers (inline buttons) ───────────────────────────────


@router.callback_query(F.data == "publish_posts")
async def cb_publish_posts(callback: CallbackQuery) -> None:
    """Publish all three cached posts to the configured channel."""
    if not settings.CHANNEL_ID:
        await callback.answer("⛔️ انتشار خودکار غیرفعال است.", show_alert=True)
        return

    user_id = callback.from_user.id
    posts = _post_cache.get(user_id)
    if posts is None:
        await callback.answer("⚠️ پستی برای انتشار یافت نشد.", show_alert=True)
        return

    await callback.answer("📡 در حال انتشار به کانال...")

    try:
        for post_text in posts.as_list():
            formatted = format_post_html(post_text)
            await callback.bot.send_message(
                chat_id=settings.CHANNEL_ID,
                text=formatted,
            )
            # Small delay between posts so they appear in order.
            await asyncio.sleep(0.5)
    except Exception as exc:
        logger.error("Failed to publish to channel: %s", exc)
        await callback.message.answer(  # type: ignore[union-attr]
            f"❌ خطا در انتشار به کانال: <code>{_escape_html(str(exc))}</code>\n"
            "مطمئن شو ربات ادمین کاناله."
        )
        return

    await callback.message.answer("✅ هر سه پست با موفقیت در کانال منتشر شدند!")  # type: ignore[union-attr]


@router.callback_query(F.data == "regenerate")
async def cb_regenerate(callback: CallbackQuery) -> None:
    """Quick hint to start a new post."""
    await callback.answer()
    await callback.message.answer(  # type: ignore[union-attr]
        "برای ساخت پست جدید، <code>/post</code> رو بفرست."
    )


# ── Catch-all for unexpected messages ────────────────────────────────


@router.message(~F.text.startswith("/"), StateFilter(None))
async def catch_all_text(message: Message) -> None:
    """Handle text messages when no wizard is active."""
    await message.answer(
        "برای ساخت پست جدید از <code>/post</code> استفاده کن.\n"
        "راهنما: <code>/help</code>"
    )


# ── Core generation pipeline ─────────────────────────────────────────


async def _run_generation(
    message: Message,
    game_name: str,
    source_team: str,
    source_link: str,
) -> None:
    """Execute the full search → LLM → format → send pipeline.

    This function is shared between one-shot mode and the wizard's
    final step so the behaviour is identical either way.
    """
    # Show a "processing" message with typing indicator.
    processing_msg = await message.answer(
        f"⏳ <b>در حال پردازش...</b>\n"
        f"🎮 بازی: {_escape_html(game_name)}\n"
        f"🔍 جستجوی اطلاعات + تولید محتوا با Cohere Command"
    )
    await message.answer_chat_action("typing")

    try:
        # 1. Web search
        search_context = await _search_service.search_game_info(game_name)

        # 2. LLM generation
        posts = await _llm_service.generate_posts(
            game_name=game_name,
            source_team=source_team,
            source_link=source_link,
            search_context=search_context,
        )

        # 3. Cache for the publish callback
        _post_cache[message.from_user.id] = posts  # type: ignore[union-attr]

    except Exception as exc:
        logger.exception("Generation pipeline failed")
        await processing_msg.edit_text(
            f"❌ <b>خطا در تولید پست</b>\n\n"
            f"<code>{_escape_html(str(exc))}</code>\n\n"
            f"دوباره تلاش کن: <code>/post</code>"
        )
        return

    # 4. Delete the "processing" message.
    try:
        await processing_msg.delete()
    except Exception:
        pass  # non-fatal

    # 5. Send each post with a copy button.
    labels = ["پست ۱ (پوستر)", "پست ۲ (معرفی)", "پست ۳ (فایل)"]
    for post_text, label in zip(posts.as_list(), labels):
        formatted = format_post_html(post_text)
        keyboard = _build_copy_keyboard(label, post_text)
        await message.answer(formatted, reply_markup=keyboard)
        await asyncio.sleep(0.3)

    # 6. Send a summary with publish button (if channel is configured).
    summary_kb = _build_summary_keyboard()
    summary_text = (
        "✅ <b>هر سه پست آماده‌ست!</b>\n\n"
        "📋 با دکمه‌های زیر هر پست رو کپی کن.\n"
    )
    if settings.CHANNEL_ID:
        summary_text += "📡 یا با دکمه‌ی «انتشار در کانال» همه رو همزمان بفرست."
    else:
        summary_text += "📡 انتشار خودکار غیرفعاله (CHANNEL_ID تنظیم نشده)."

    await message.answer(summary_text, reply_markup=summary_kb)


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

        Team Name | https://link.com
        Team Name (https://link.com)
        Team Name - https://link.com
        Team Name
        https://link.com  (link only → team becomes "نامشخص")

    Returns ``(team_name, source_link)``.  If no link is found,
    ``source_link`` is an empty string.
    """
    text = text.strip()

    # "Team (https://link)" format
    match = re.match(r"^(.+?)\s*\((https?://[^\s)]+)\)\s*$", text)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    # "Team | link" format
    if "|" in text:
        parts = text.split("|", 1)
        return parts[0].strip(), parts[1].strip()

    # "Team - link" format (only if there's a URL after the dash)
    match = re.match(r"^(.+?)\s+-\s+(https?://\S+)\s*$", text)
    if match:
        return match.group(1).strip(), match.group(2).strip()

    # Multi-line: "Team\nlink"
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if len(lines) >= 2 and re.match(r"https?://", lines[1]):
        return lines[0], lines[1]

    # Just a URL → team unknown
    if re.match(r"https?://", text):
        return "نامشخص", text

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


def _build_summary_keyboard() -> InlineKeyboardMarkup:
    """Build the summary keyboard (publish / regenerate)."""
    buttons: list[list[InlineKeyboardButton]] = []

    if settings.CHANNEL_ID:
        buttons.append([
            InlineKeyboardButton(
                text="📡 انتشار در کانال",
                callback_data="publish_posts",
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="🔄 ساخت پست جدید",
            callback_data="regenerate",
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ── Misc helpers ─────────────────────────────────────────────────────


def _escape_html(text: str) -> str:
    """Quick HTML escaper for inline use in handler strings."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
