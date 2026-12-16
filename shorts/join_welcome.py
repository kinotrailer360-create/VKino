import logging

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
    "📺 ВК: https://vk.ru/v_v_kino"
)

def build_join_welcome_router(channel_id: int) -> Router:
    if channel_id >= 0:
        raise ValueError("Expected a negative Telegram channel ID")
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
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                request_timeout=8,
            )
        except TelegramAPIError as exc:
            logger.info("360 welcome unavailable: %s", type(exc).__name__)
        await bot.approve_chat_join_request(
            chat_id=channel_id, user_id=request.from_user.id, request_timeout=12
        )

    return welcome_router
