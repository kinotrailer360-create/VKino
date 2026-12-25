import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetChatMember
from shorts.join_welcome import JOIN_PROMPT, build_join_welcome_router

class JoinSubscriptionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.router = build_join_welcome_router(-100123456)
        self.join = self.router.chat_join_request.handlers[0].callback
        self.bot = AsyncMock()
        self.bot.send_message.return_value = NS(message_id=7)
        self.bot.approve_chat_join_request.return_value = True
        self.request = NS(chat=NS(id=-100123456, type="channel"), from_user=NS(id=444), user_chat_id=444)
    def member(self, status, is_member=False):
        self.bot.get_chat_member.return_value = NS(status=status, is_member=is_member)
    async def test_unsubscribed_is_not_approved(self):
        self.member("left")
        await self.join(self.request, self.bot)
        self.bot.get_chat_member.assert_awaited_once_with("@KinoMir360", 444, request_timeout=8)
        self.bot.approve_chat_join_request.assert_not_awaited()
        markup=self.bot.send_message.call_args.kwargs["reply_markup"]
        self.assertEqual(markup.inline_keyboard[0][0].url,"https://t.me/KinoMir360")
        self.assertEqual(markup.inline_keyboard[1][0].callback_data,"sub:check")
    async def test_subscribed_approved(self):
        self.member("member")
        await self.join(self.request, self.bot)
        self.bot.approve_chat_join_request.assert_awaited_once_with(chat_id=-100123456,user_id=444,request_timeout=12)
    async def test_api_error_fails_closed(self):
        self.bot.get_chat_member.side_effect=TelegramBadRequest(method=GetChatMember(chat_id="@KinoMir360",user_id=444),message="check failed")
        await self.join(self.request,self.bot)
        self.bot.approve_chat_join_request.assert_not_awaited()
    async def test_check_button_approves_only_after_subscription(self):
        cb=NS(from_user=NS(id=444),message=NS(edit_text=AsyncMock()),answer=AsyncMock())
        handler=self.router.callback_query.handlers[0].callback
        self.member("left")
        await handler(cb,self.bot)
        self.bot.approve_chat_join_request.assert_not_awaited()
        self.member("member")
        await handler(cb,self.bot)
        self.bot.approve_chat_join_request.assert_awaited_once_with(chat_id=-100123456,user_id=444,request_timeout=12)
        cb.message.edit_text.assert_awaited_once()
    async def test_callback_filter_does_not_intercept_normal_subscription(self):
        handler=self.router.callback_query.handlers[0]
        cb=NS(data="sub:check",message=NS(chat=NS(type="private"),text=JOIN_PROMPT))
        matched,_=await handler.check(cb)
        self.assertTrue(matched)
        cb.message.text="Обычная подписка на канал"
        matched,_=await handler.check(cb)
        self.assertFalse(matched)
    async def test_other_channel_ignored(self):
        self.request.chat.id=-100999
        await self.join(self.request,self.bot)
        self.bot.get_chat_member.assert_not_awaited()
        self.bot.approve_chat_join_request.assert_not_awaited()
    async def test_admin_is_member(self):
        self.member("administrator")
        await self.join(self.request,self.bot)
        self.bot.approve_chat_join_request.assert_awaited_once()
    async def test_restricted_not_member_denied(self):
        self.member("restricted",False)
        await self.join(self.request,self.bot)
        self.bot.approve_chat_join_request.assert_not_awaited()
if __name__=="__main__":
    unittest.main()
