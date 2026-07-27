"""
middlewares.py
==============
Aiogram middleware that gates every update behind the ``ADMIN_IDS``
allow-list defined in ``.env``.

Non-admin users are silently ignored – their updates never reach the
handlers.  This is the single enforcement point for access control,
so individual handlers don't need to repeat the check.

To extend the bot with a public-facing welcome flow in the future,
simply register a separate router *without* this middleware for the
public commands, and keep the admin router gated.
"""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from config import settings

logger = logging.getLogger(__name__)


class AdminGuardMiddleware(BaseMiddleware):
    """Block updates from users not listed in ``ADMIN_IDS``."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        # Resolve the user from whatever update type we received.
        user = getattr(event, "from_user", None)
        if user is None and isinstance(event, Update):
            # Try common sub-objects.
            for attr in ("message", "callback_query", "edited_message"):
                sub = getattr(event, attr, None)
                if sub is not None:
                    user = getattr(sub, "from_user", None)
                    if user:
                        break

        if user is None:
            # No user context (e.g. channel_post) – allow through so
            # the handler can decide what to do.
            return await handler(event, data)

        if not settings.is_admin(user.id):
            logger.debug("Blocked update from non-admin user %s", user.id)
            return None  # swallow the update silently

        return await handler(event, data)
