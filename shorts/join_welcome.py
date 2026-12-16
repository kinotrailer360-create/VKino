import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatJoinRequest, LinkPreviewOptions

logger = logging.getLogger(__name__)
WELCOME = (
    "Спасибо за заявку в «360»! 🍿\n\n"
    "Подписывайся и на другие площадки KinoMir360:\n"
    "🎬 Telegram: https://t.me/KinoMir360\n"
    "▶️ YouTube: https://www.youtube.com/@KinoMir360\n"
    "💬 MAX: https://max.ru/se14155241_biz\n"
    "📺 ВК: https://vk.ru/v_v_kino\n\n"
    "🍿 Смотреть кино онлайн в Telegram: https://t.me/VKino_360bot?start=997_31770422"
)

def build_join_welcome_router(channel_id: int) -> Router:
    if channel_id >= 0:
        raise ValueError("Expected a negative Telegram channel ID")
    link_path = Path(os.getenv("VKINO_DATA", "/data")) / ".join_welcome_360_link"
    try:
        channel_link = link_path.read_text(encoding="utf-8").strip()
    except OSError:
        channel_link = ""
    if not re.fullmatch(r"https://t\.me/\+[A-Za-z0-9_-]+", channel_link):
        channel_link = ""

    preview = LinkPreviewOptions(is_disabled=True)
    welcome_router = Router(name="join_welcome_360")

    @welcome_router.chat_join_request()
    async def accept_360(request: ChatJoinRequest, bot: Bot) -> None:
        if request.chat.id != channel_id or request.chat.type != "channel":
            return
        try:
            # The pre-approval DM window ends once the request is processed.
            await bot.send_message(
                chat_id=request.user_chat_id,
                text=WELCOME,
                parse_mode=None,
                link_preview_options=preview,
                request_timeout=8,
            )
        except TelegramAPIError as exc:
            logger.info("360 welcome unavailable: %s", type(exc).__name__)
        confirmation = None
        if channel_link:
            try:
                # A requester can be contacted only until their request is processed.
                confirmation = await bot.send_message(
                    chat_id=request.user_chat_id,
                    text=f'🎬 Канал «360»\n{channel_link}',
                    parse_mode=None,
                    link_preview_options=preview,
                    request_timeout=8,
                )
            except TelegramAPIError as exc:
                logger.info("360 channel link message unavailable: %s", type(exc).__name__)

        approved = await bot.approve_chat_join_request(
            chat_id=channel_id, user_id=request.from_user.id, request_timeout=12
        )
        if approved and confirmation is not None:
            try:
                await bot.edit_message_text(
                    chat_id=request.user_chat_id,
                    message_id=confirmation.message_id,
                    text=f'✅ Заявка принята! Переходи в канал «360»:\n{channel_link}',
                    parse_mode=None,
                    link_preview_options=preview,
                    request_timeout=8,
                )
            except TelegramAPIError as exc:
                logger.info("360 approval message edit unavailable: %s", type(exc).__name__)

    return welcome_router
