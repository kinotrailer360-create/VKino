import logging
import os
import re
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (CallbackQuery, ChatJoinRequest, InlineKeyboardButton,
                           InlineKeyboardMarkup, LinkPreviewOptions)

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

MAIN_CHANNEL = "@KinoMir360"
JOIN_PROMPT = "🔒 Для вступления в канал «360» сначала подпишись на KinoMir360."

async def _subscribed(bot: Bot, user_id: int) -> bool:
    # Не используем мягкий режим и кэш обычного бота: новая заявка требует свежей проверки.
    try:
        member = await bot.get_chat_member(MAIN_CHANNEL, user_id, request_timeout=8)
    except TelegramAPIError as exc:
        logger.warning("360 subscription check failed: %s", type(exc).__name__)
        return False
    status = str(getattr(member.status, "value", member.status))
    return status in ("creator", "administrator", "member") or (
        status == "restricted" and bool(getattr(member, "is_member", False))
    )

def _join_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Подписаться на KinoMir360", url="https://t.me/KinoMir360")],
        [InlineKeyboardButton(text="✅ Я подписался", callback_data="sub:check")],
    ])

ENTRY_PENDING = "🎬 Подписка подтверждена. Принимаем заявку…"
ENTRY_ACCEPTED = "<b>✅ ЗАЯВКА ПРИНЯТА!</b>\n\n🍿 Добро пожаловать в канал <b>«360»</b>."
ENTRY_FAILED = "Не удалось принять заявку. Попробуй ещё раз."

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
    entry_text = ENTRY_ACCEPTED + ("\n\nНажми кнопку ниже, чтобы открыть канал." if channel_link else "")
    entry_markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎬 ПЕРЕЙТИ В КАНАЛ «360»", url=channel_link)],
    ]) if channel_link else None

    async def prepare_entry(bot: Bot, chat_id: int):
        # Окно для сообщений по заявке закрывается сразу после её обработки.
        try:
            return await bot.send_message(
                chat_id=chat_id, text=ENTRY_PENDING, parse_mode=None,
                link_preview_options=preview, request_timeout=8,
            )
        except TelegramAPIError as exc:
            logger.info("360 entry card unavailable: %s", type(exc).__name__)
            return None

    async def finish_entry(bot: Bot, chat_id: int, confirmation, approved: bool) -> bool:
        if confirmation is None:
            return False
        try:
            await bot.edit_message_text(
                chat_id=chat_id, message_id=confirmation.message_id,
                text=entry_text if approved else ENTRY_FAILED,
                parse_mode="HTML" if approved else None,
                reply_markup=entry_markup if approved else None,
                link_preview_options=preview, request_timeout=8,
            )
            return True
        except TelegramAPIError as exc:
            logger.info("360 entry card edit unavailable: %s", type(exc).__name__)
            return False

    @welcome_router.chat_join_request()
    async def accept_360(request: ChatJoinRequest, bot: Bot) -> None:
        if request.chat.id != channel_id or request.chat.type != "channel":
            return
        if not await _subscribed(bot, request.from_user.id):
            try:
                await bot.send_message(
                    chat_id=request.user_chat_id,
                    text=JOIN_PROMPT + "\n\nПосле подписки нажми «✅ Я подписался».",
                    parse_mode=None, reply_markup=_join_markup(),
                    link_preview_options=preview, request_timeout=8,
                )
            except TelegramAPIError as exc:
                logger.warning("360 subscription prompt unavailable: %s", type(exc).__name__)
            return

        try:
            await bot.send_message(
                chat_id=request.user_chat_id, text=WELCOME, parse_mode=None,
                link_preview_options=preview, request_timeout=8,
            )
        except TelegramAPIError as exc:
            logger.info("360 welcome unavailable: %s", type(exc).__name__)
        confirmation = await prepare_entry(bot, request.user_chat_id)
        try:
            approved = await bot.approve_chat_join_request(
                chat_id=channel_id, user_id=request.from_user.id, request_timeout=12
            )
        except TelegramAPIError as exc:
            logger.info("360 approval unavailable: %s", type(exc).__name__)
            approved = False
        await finish_entry(bot, request.user_chat_id, confirmation, approved)

    @welcome_router.callback_query(
        F.data == "sub:check", F.message.chat.type == "private",
        F.message.text.startswith(JOIN_PROMPT),
    )
    async def recheck_360(callback: CallbackQuery, bot: Bot) -> None:
        if not await _subscribed(bot, callback.from_user.id):
            await callback.answer("Подписка пока не подтверждена. Подпишись и повтори проверку.", show_alert=True)
            return
        chat_id = callback.message.chat.id
        # Создаём отдельную последнюю карточку, пока заявка ещё не принята.
        confirmation = await prepare_entry(bot, chat_id)
        try:
            approved = await bot.approve_chat_join_request(
                chat_id=channel_id, user_id=callback.from_user.id, request_timeout=12
            )
        except TelegramAPIError as exc:
            logger.info("360 approval unavailable: %s", type(exc).__name__)
            approved = False
        card_ok = await finish_entry(bot, chat_id, confirmation, approved)
        if not approved:
            await callback.answer("Не удалось принять заявку. Проверь, что она ещё действует, и повтори.", show_alert=True)
            return
        await callback.answer("✅ Заявка принята!")
        try:
            if card_ok:
                # Здесь остаётся только список площадок, вход в канал — отдельной карточкой ниже.
                await callback.message.edit_text(
                    WELCOME, parse_mode=None, reply_markup=None,
                    link_preview_options=preview, request_timeout=8,
                )
            else:
                # Если отдельное сообщение создать нельзя, не теряем кнопку входа.
                await callback.message.edit_text(
                    entry_text, parse_mode="HTML", reply_markup=entry_markup,
                    link_preview_options=preview, request_timeout=8,
                )
        except TelegramAPIError as exc:
            logger.info("360 confirmation edit unavailable: %s", type(exc).__name__)

    return welcome_router
