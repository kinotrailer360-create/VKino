import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy

import pytest

from shorts import lumean

PRICE = {"chunks_count": 2, "total_effective_length": 1000, "total_price_units": 866}
PREVIEW = {"status": "ready", "summary": {
    **PRICE, "caps_ok": True, "cost_display": {
        "display_currency": "rub", "amounts": {"rub": {"amount": 46}}
    }
}}


@pytest.fixture
def profile(monkeypatch):
    cfg = {"tts_settings": {"voice_id": "test_narrator", "model_id": "eleven_v4",
                            "prev_next_text": False, "voice_settings": {"speed": 1.17}}}
    monkeypatch.setattr(lumean, "SERVICE", "elevenlabs")
    monkeypatch.setattr(lumean, "VOICE_ID", "test_narrator")
    monkeypatch.setattr(lumean, "_restored_config", cfg)
    return cfg


def test_preview_is_free_and_keeps_voice(profile, monkeypatch):
    async def tpl(session, service, voice):
        assert (service, voice) == ("elevenlabs", "test_narrator")
        return "template-1"

    async def call(session, method, path, *, json):
        assert (method, path) == ("POST", "/orders/chunks/preview")
        assert json == {
            "template_id": "template-1", "input_text": "А. {{pause=0.25}} Б.",
            "config_override": {"tts_settings": {"prev_next_text": True, "request_ids": False}},
        }
        return PREVIEW

    before = deepcopy(profile)
    monkeypatch.setattr(lumean, "_template_id", tpl)
    monkeypatch.setattr(lumean, "_call", call)
    quote = asyncio.run(lumean.quote_context("А. {{pause=0.25}} Б."))
    assert quote["price"] == {**PRICE, "rub_minor": 46}
    assert profile == before


@pytest.mark.parametrize("summary", [None, {"chunks_count": 2}, {**PRICE, "caps_ok": False},
                                     {**PRICE, "caps_ok": True, "has_blocked_content": True}])
def test_bad_preflight_cannot_reach_paid_endpoint(summary, monkeypatch):
    async def call(session, method, path, **kwargs):
        assert path == "/orders/chunks/preview"
        return {"status": "ready", "summary": summary}
    monkeypatch.setattr(lumean, "_call", call)
    with pytest.raises(lumean.LumeanError):
        asyncio.run(lumean._context_price(None, {}))


def test_quote_rechecks_same_inputs_and_uses_one_paid_order(profile, monkeypatch, tmp_path):
    payload = lumean.context_payload("template", "Полный тестовый сценарий")
    calls = []

    async def call(session, method, path, *, json):
        calls.append((method, path, json))
        return PREVIEW if path.endswith("/preview") else {"id": "test-order"}

    class Receipt:
        async def settle(self, _, audit):
            assert audit["chars"] == 1000

    @asynccontextmanager
    async def guard(*args):
        yield Receipt()

    async def wait(*args):
        return ["one-audio"]

    async def download(session, file, out):
        assert file == "one-audio"
        return out

    monkeypatch.setattr(lumean, "_call", call)
    monkeypatch.setattr(lumean, "_wait_files", wait)
    monkeypatch.setattr(lumean, "_download", download)
    monkeypatch.setattr(lumean.budget, "guard", guard)
    monkeypatch.setattr(lumean.usage, "record", lambda *args: None)
    q = {"profile": lumean.context_profile(), "template": "template",
         "text": payload["input_text"], "price": {**PRICE, "rub_minor": 46}}
    result = tmp_path / "chapter.mp3"
    assert asyncio.run(lumean.synthesize_context(q, result, "test")) == result
    assert calls == [("POST", "/orders/chunks/preview", payload),
                     ("POST", "/orders", {**payload, "name": "test"})]


def test_quote_price_or_voice_changed_does_not_order(profile, monkeypatch, tmp_path):
    async def call(session, method, path, **kwargs):
        assert path == "/orders/chunks/preview"
        return PREVIEW
    monkeypatch.setattr(lumean, "_call", call)
    q = {"profile": lumean.context_profile(), "template": "template", "text": "Text", "price": PRICE}
    with pytest.raises(lumean.LumeanError, match="цена или настройки изменились"):
        asyncio.run(lumean.synthesize_context(q, tmp_path / "chapter.mp3", "test"))
    profile["tts_settings"]["voice_settings"]["speed"] = 1.15
    with pytest.raises(lumean.LumeanError, match="настройки голоса изменились"):
        asyncio.run(lumean.synthesize_context(q, tmp_path / "chapter.mp3", "test"))


def test_telegram_confirmation_is_one_time(profile, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv("BOT_TOKEN", "123456:fake-test-token-not-sent")
    monkeypatch.setenv("KINOPOISK_TOKEN", "fake-test-token-not-sent")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    import bot

    shown = []
    jobs = []
    stored = {"revision": "123", "speech": ["Тест."], "context_quote": {
        "expires": bot.time.time() + 60,
        "profile": lumean.context_profile(),
    }}

    async def current(chat_id):
        return deepcopy(stored)

    async def set_setting(key, value):
        import json
        stored.clear()
        stored.update(json.loads(value))

    async def enabled():
        return True

    async def answer(text):
        shown.append(text)
        return SimpleNamespace(delete=delete)

    async def delete():
        return None

    async def render(message, saved, speech, context_quote=None):
        assert "context_quote" not in stored
        assert speech == ["Тест."]
        jobs.append(context_quote)

    monkeypatch.setattr(bot, "narrator_saved", current)
    monkeypatch.setattr(bot, "set_shorts_setting", set_setting)
    monkeypatch.setattr(bot, "narrator_context_enabled", enabled)
    monkeypatch.setattr(bot, "narrator_render", render)
    message = SimpleNamespace(chat=SimpleNamespace(id=1), answer=answer)

    async def scenario():
        await bot.narrator_confirm_context(message, "123")
        await bot.narrator_confirm_context(message, "123")
    asyncio.run(scenario())
    assert len(jobs) == 1
    assert "уже использован" in shown[-1]


def test_narrator_button_selects_mode_for_this_text_only(profile, monkeypatch):
    from types import SimpleNamespace
    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage
    monkeypatch.setenv("BOT_TOKEN", "123456:fake-test-token-not-sent")
    monkeypatch.setenv("KINOPOISK_TOKEN", "fake-test-token-not-sent")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    import bot

    shown = []
    async def answer(text=None, **kwargs):
        shown.append((text, kwargs.get("reply_markup")))

    async def load_voice():
        pass

    async def do_not_write(*args):
        pytest.fail("The picker must not persist a voice setting")

    monkeypatch.setattr(bot, "ADMIN_IDS", {1})
    monkeypatch.setattr(bot, "load_voice", load_voice)
    monkeypatch.setattr(bot, "set_shorts_setting", do_not_write)
    user = SimpleNamespace(id=1)
    message = SimpleNamespace(chat=SimpleNamespace(id=1), from_user=user, answer=answer)
    state = FSMContext(MemoryStorage(), StorageKey(bot_id=10, chat_id=1, user_id=1))

    async def click(data):
        await bot.post_buttons(SimpleNamespace(from_user=user, message=message, data=data, answer=answer), state)

    async def scenario():
        await click("pt:nar")
        assert await state.get_state() == bot.PostState.narrate_mode.state
        buttons = [row[0] for row in shown[-1][1].inline_keyboard]
        assert [x.text for x in buttons] == ["🎙 Обычная", "🔗 С соседним текстом"]
        await click(buttons[1].callback_data)
        assert await state.get_state() == bot.PostState.narrate.state
        assert await state.get_data() == {"narrator_mode": "context"}
        assert "после подтверждения" in shown[-1][0]

        await click("pt:nar")
        current = [row[0] for row in shown[-1][1].inline_keyboard]
        await click(buttons[1].callback_data)
        assert "неактуален" in shown[-1][0]
        await click(current[0].callback_data)
        assert await state.get_data() == {"narrator_mode": "normal"}

    asyncio.run(scenario())


def test_per_text_mode_overrides_default_without_starting_paid_job(profile, monkeypatch):
    import json
    from types import SimpleNamespace
    monkeypatch.setenv("BOT_TOKEN", "123456:fake-test-token-not-sent")
    monkeypatch.setenv("KINOPOISK_TOKEN", "fake-test-token-not-sent")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    import bot

    stored, calls = {}, []
    async def never_use_global():
        pytest.fail("Explicit mode must not read the global context toggle")

    async def load_voice():
        pass

    async def setting(key, value):
        assert key == "narrator_last:1"
        stored.clear()
        stored.update(json.loads(value))

    async def current(chat_id):
        return deepcopy(stored)

    async def quote(text):
        calls.append("preview")
        return {"price": PRICE, "profile": lumean.context_profile()}

    async def render(message, saved, speech, context_quote=None):
        calls.append("context" if context_quote else "normal")
        if context_quote:
            assert "context_quote" not in stored

    async def answer(*args, **kwargs):
        return SimpleNamespace(delete=load_voice)

    monkeypatch.setattr(bot, "load_voice", load_voice)
    monkeypatch.setattr(bot, "narrator_context_enabled", never_use_global)
    monkeypatch.setattr(bot, "narrator_saved", current)
    monkeypatch.setattr(bot, "set_shorts_setting", setting)
    monkeypatch.setattr(bot, "_edit_quiet", answer)
    monkeypatch.setattr(bot, "narrator_render", render)
    monkeypatch.setattr(lumean, "quote_context", quote)
    message = SimpleNamespace(chat=SimpleNamespace(id=1), answer=answer)

    async def scenario():
        saved = {"speech": ["Тест."], "revision": "new", "mode": "context"}
        await bot.narrator_submit_or_quote(message, saved, message)
        assert calls == ["preview"]
        assert stored["mode"] == "context"
        await bot.narrator_confirm_context(message, "new")
        await bot.narrator_confirm_context(message, "new")
        assert calls == ["preview", "context"]
        await bot.narrator_submit_or_quote(message, {**saved, "mode": "normal"}, message)
        assert calls == ["preview", "context", "normal"]

    asyncio.run(scenario())
