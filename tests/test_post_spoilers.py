"""Regression tests for the publication handlers without startup/network side effects."""
import ast
import asyncio
from html import escape, unescape
from pathlib import Path
import os
import re
import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.types import Message, MessageEntity, InputMediaPhoto, InputMediaVideo
from aiogram.utils.text_decorations import html_decoration

SOURCE = Path(__file__).resolve().parents[1] / "bot.py"
if not SOURCE.exists():
    SOURCE = Path(__file__).with_name("bot.py")


def handlers():
    ns = dict(globals(), unescape=unescape, html_decoration=html_decoration, InputMediaPhoto=InputMediaPhoto,
              InputMediaVideo=InputMediaVideo, re=re, os=os, Bot=object, Any=object, FSMContext=object, SIGNATURE='\n\n🎬 <a href="https://t.me/KinoMir360">KinoMir360</a>',
              SIGN_LEN=14, ADMIN_IDS={1}, TelegramBadRequest=Exception,
              POST_CHANNEL="@test", _manual_album_batches={}, PostState=SimpleNamespace(manual=SimpleNamespace(state="manual")), SpoilerPublicationHeld=type("SpoilerPublicationHeld", (RuntimeError,), {}), _publish_post_poll=AsyncMock(), offer_post=AsyncMock(), post_caption=lambda text: escape(text), _post_meta=AsyncMock(), post_keyboard=lambda *_, **kw: None)
    names = {"_manual_post_markup", "_post_spoiler_flags", "_post_visible_length", "_send_post_media", "manual_post_text", "_finish_manual_post", "post_edit_text", "_post_parts", "_publish_post", "_post_media_info"}
    nodes = []
    for node in ast.parse(SOURCE.read_text()).body:
        if getattr(node, 'name', '') in names:
            node.decorator_list = []
            nodes.append(node)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), ns)
    return ns


def incoming(**extra):
    return Message.model_validate(dict(message_id=7, date=0, chat=dict(id=1,type="private"),
                                       from_user=dict(id=1,is_bot=False,first_name="Автор"), **extra))


def test_manual_text_keeps_telegram_spoiler_and_unicode_offsets():
    ns = handlers()
    message = incoming(text="🍿 Заголовок\nСекрет & <опасность>", entities=[
        dict(type="spoiler", offset=13, length=20)
    ])
    stub = SimpleNamespace(text=message.text, entities=message.entities, from_user=message.from_user,
                           chat=message.chat, bot=SimpleNamespace(), answer=AsyncMock(return_value=SimpleNamespace(message_id=10)))
    state = SimpleNamespace(clear=AsyncMock(), get_data=AsyncMock(return_value={}))
    asyncio.run(ns["manual_post_text"](stub, state))
    html = stub.answer.await_args.args[0]
    assert "<tg-spoiler>Секрет &amp; &lt;опасность&gt;</tg-spoiler>" in html


def test_caption_edit_does_not_remove_spoiler():
    ns = handlers()
    ns["_post_meta"].return_value = {"kind": "caption", "text_spoiler": True}
    stub = SimpleNamespace(text="Заголовок\nСекрет", entities=[MessageEntity(type="spoiler", offset=10, length=6)], chat=SimpleNamespace(id=1),
                           bot=SimpleNamespace(edit_message_caption=AsyncMock()), answer=AsyncMock())
    state = SimpleNamespace(clear=AsyncMock(), get_data=AsyncMock(return_value={"post_first": 10}))
    asyncio.run(ns["post_edit_text"](stub, state))
    assert "<tg-spoiler>Секрет</tg-spoiler>" in stub.bot.edit_message_caption.await_args.kwargs["caption"]


def test_manual_media_first_uses_single_native_caption_and_preserves_media_spoiler():
    ns = handlers()
    bot = SimpleNamespace(send_photo=AsyncMock(return_value=SimpleNamespace(message_id=10)), send_message=AsyncMock())
    stub = SimpleNamespace(chat=SimpleNamespace(id=1), bot=bot, answer=AsyncMock())
    state = SimpleNamespace(clear=AsyncMock(), get_data=AsyncMock())
    asyncio.run(ns["_finish_manual_post"](stub,state,"<tg-spoiler>Секрет</tg-spoiler>",[
        {"type":"photo","id":"p","spoiler":True}
    ]))
    assert bot.send_message.await_count == 0
    args=bot.send_photo.await_args.kwargs
    assert args["caption"] == "<tg-spoiler>Секрет</tg-spoiler>"
    assert args["has_spoiler"] is True and args["show_caption_above_media"] is False
    assert ns["offer_post"].await_args.args[2:4] == ([10],"caption")


def test_long_caption_keeps_text_below_media_and_uses_visible_length():
    ns = handlers()
    calls = []
    async def photo(*a, **k):
        calls.append(("media",k))
        return SimpleNamespace(message_id=10)
    async def body(*a, **k):
        calls.append(("text",a[1]))
        return SimpleNamespace(message_id=11)
    bot = SimpleNamespace(send_photo=photo, send_message=body)
    html = "<tg-spoiler>" + ("э"*1025) + "</tg-spoiler>"
    ids,kind = asyncio.run(ns["_send_post_media"](bot,1,[{"type":"photo","id":"p"}],html))
    assert [a[0] for a in calls] == ["media","text"]
    assert calls[1][1] == html and (ids,kind) == ([10,11],"text")
    assert ns["_post_visible_length"]("<b>" + ("&amp;"*1000) + "</b>") == 1000



def test_published_spoiler_blocks_unprotected_forwarding_on_every_message(monkeypatch):
    monkeypatch.setenv("VKINO_VERIFIED_SPOILER_MIRRORS", "1")
    ns = handlers()
    ns["_post_meta"].return_value={"ids":[10,11],"text_spoiler":True}
    bot=SimpleNamespace(copy_messages=AsyncMock(),copy_message=AsyncMock())
    asyncio.run(ns["_publish_post"](bot,1,10))
    assert bot.copy_messages.await_args.kwargs["protect_content"] is True
    ns["_post_meta"].return_value={"ids":[12]}
    asyncio.run(ns["_publish_post"](bot,1,12))
    assert not bot.copy_messages.await_args.kwargs.get("protect_content")


def test_unverified_max_route_holds_spoiler_without_touching_telegram(monkeypatch):
    monkeypatch.delenv("VKINO_VERIFIED_SPOILER_MIRRORS", raising=False)
    ns=handlers()
    ns["POST_CHANNEL"]="@KinoMir360"
    ns["_post_meta"].return_value={"ids":[10],"media_spoiler":True}
    bot=SimpleNamespace(copy_messages=AsyncMock(),copy_message=AsyncMock())
    with pytest.raises(ns["SpoilerPublicationHeld"], match="MAX"):
        asyncio.run(ns["_publish_post"](bot,1,10))
    bot.copy_message.assert_not_called()
    bot.copy_messages.assert_not_called()


def test_text_immediately_after_album_waits_for_the_media():
    ns = handlers()
    ns["_finish_manual_post"] = AsyncMock()
    stub = SimpleNamespace(text="Подпись", entities=[], from_user=SimpleNamespace(id=1), chat=SimpleNamespace(id=1))
    state = SimpleNamespace(get_state=AsyncMock(return_value="manual"),
                            get_data=AsyncMock(return_value={"manual_post_media":[{"type":"photo","id":"p"}]}))

    async def scenario():
        event=asyncio.Event()
        ns["_manual_album_batches"][(1, "album")]=([],event)
        task=asyncio.create_task(ns["manual_post_text"](stub,state))
        await asyncio.sleep(0)
        ns["_finish_manual_post"].assert_not_called()
        event.set()
        await task
        assert ns["_finish_manual_post"].await_args.args[-1] == [{"type":"photo","id":"p"}]

    asyncio.run(scenario())
