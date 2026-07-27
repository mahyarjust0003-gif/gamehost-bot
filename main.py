"""
main.py
=======
Entry point for the Telegram Game Host Bot.

Wires together the Dispatcher, Router, and AdminGuardMiddleware, then
starts long-polling.  Run with::

    python main.py

The bot uses ``MemoryStorage`` for FSM state.  For a production
multi-process deployment, swap to ``RedisStorage``.

Cloud deployment (Render.com)
-----------------------------
Render's free **Web Service** plan requires the process to bind to the
port specified in the ``$PORT`` environment variable within 60 seconds,
otherwise the deploy fails its health check.  This module therefore
starts a tiny HTTP "health check" server (using aiohttp, which is
already a dependency) on ``$PORT``, **alongside** the Telegram polling
loop.  Both run concurrently in the same event loop.

The health endpoint responds ``200 OK`` to ``GET /`` and ``GET /health``
so Render (and external uptime monitors like UptimeRobot) can keep the
free instance alive.

Logging is configured with ``loguru`` for pretty, structured output.
If loguru is unavailable, a standard ``logging.basicConfig`` fallback
kicks in.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import settings
from handlers.admin import router as admin_router
from middlewares import AdminGuardMiddleware

# ── Logging setup ────────────────────────────────────────────────────


class _LoguruHandler(logging.Handler):
    """Bridge stdlib logging records into loguru."""

    def emit(self, record: logging.LogRecord) -> None:  # pragma: no cover
        try:
            from loguru import logger as lg

            lg.opt(
                depth=6,
                exception=record.exc_info,
            ).log(record.levelname, record.getMessage())
        except Exception:
            self.handleError(record)


try:
    from loguru import logger as _loguru_logger

    # Remove default loguru handler and add a custom one.
    _loguru_logger.remove()
    _loguru_logger.add(
        sys.stderr,
        level="INFO",
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        colorize=True,
    )
    # Bridge stdlib logging to loguru.
    logging.basicConfig(
        level=logging.INFO,
        handlers=[_LoguruHandler()],
    )
except ImportError:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s:%(line)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

logger = logging.getLogger(__name__)


# ── Health-check HTTP server (for Render / Railway / Fly.io) ─────────


async def _health_handler(request: web.Request) -> web.Response:
    """Minimal health endpoint returning 200 OK.

    Render pings this path to confirm the service is alive.  We also
    expose ``/health`` for external uptime monitors (UptimeRobot, etc.)
    so the free instance doesn't spin down from inactivity.
    """
    return web.Response(text="OK", status=200)


async def _run_health_server(port: int) -> None:
    """Start a tiny aiohttp server on *port* and keep it alive.

    Runs forever (until cancelled) so it stays up alongside the polling
    loop for the entire lifetime of the process.
    """
    app = web.Application()
    app.router.add_get("/", _health_handler)
    app.router.add_get("/health", _health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("Health check server listening on 0.0.0.0:%s", port)
    try:
        # Block forever — the server keeps handling requests in the
        # background; we just need this task to stay alive.
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        await runner.cleanup()
        raise


# ── Bot bootstrap ────────────────────────────────────────────────────


async def main() -> None:
    """Initialize the bot, dispatcher, and middleware; start polling."""
    logger.info("Starting Telegram Game Host Bot...")

    # Validate configuration early.
    if not settings.BOT_TOKEN or "example" in settings.BOT_TOKEN.lower():
        logger.error("BOT_TOKEN is not set! Copy .env.example to .env and fill it in.")
        sys.exit(1)

    # Cohere API token is now OPTIONAL — the bot works in formatting-only
    # mode without any LLM.  We just warn if it's missing.
    if not settings.COHERE_API_TOKEN or "example" in settings.COHERE_API_TOKEN.lower():
        logger.info(
            "COHERE_API_TOKEN not set — running in formatting-only mode "
            "(no LLM generation). This is fine for the current flow."
        )

    if not settings.admin_ids_list:
        logger.warning(
            "ADMIN_IDS is empty! No one will be able to use the bot. "
            "Add your Telegram user ID to .env."
        )

    logger.info(
        "Config loaded → admins=%s, channel=%s",
        settings.admin_ids_list,
        settings.CHANNEL_ID or "(disabled)",
    )

    # ── Start the health-check server FIRST ──────────────────────────
    # Render requires binding to $PORT within 60s, so we start the HTTP
    # server before doing any network calls to Telegram.  On a local
    # machine (no $PORT set) we skip it.
    port = int(os.environ.get("PORT", "0"))
    health_task: asyncio.Task | None = None
    if port:
        logger.info("Detected cloud environment (PORT=%s) → starting health server", port)
        health_task = asyncio.create_task(_run_health_server(port))
    else:
        logger.info("Running locally (no PORT env) → skipping health server")

    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher(storage=MemoryStorage())

    # Register the admin router and gate it with the admin middleware.
    admin_router.message.middleware(AdminGuardMiddleware())
    admin_router.callback_query.middleware(AdminGuardMiddleware())
    dp.include_router(admin_router)

    # Drop pending updates so the bot starts clean.
    await bot.delete_webhook(drop_pending_updates=True)

    me = await bot.get_me()
    logger.info("Bot online → @%s (id=%s)", me.username, me.id)
    logger.info("Send /post to start generating game posts.")

    # ── Start polling (blocks until the process is killed) ───────────
    try:
        await dp.start_polling(bot)
    finally:
        # Clean up the health server alongside the bot.
        if health_task is not None:
            health_task.cancel()
            try:
                await health_task
            except asyncio.CancelledError:
                pass
        await bot.session.close()
        logger.info("Bot stopped.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Process interrupted by user.")
    except Exception:
        logger.exception("Fatal error in main loop.")
