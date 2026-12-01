import asyncio
from shorts import ai, daily, narrator

def test_free_route_skips_cooldown_and_reports(monkeypatch):
    monkeypatch.setattr(ai, "RESERVE_KEY", "test")
    monkeypatch.setattr(ai, "BEAT_KEY", "test")
    monkeypatch.setattr(ai, "BEAT_MODEL", "test-free")
    monkeypatch.setattr(ai, "_slow_until", 0)
    monkeypatch.setattr(ai, "cooling", lambda name: "quota" if name == "reserve" else None)
    async def gemini(*args):
        raise ai.AIError("unavailable")
    async def beat(*args, **kwargs):
        assert kwargs["model"] == "test-free"
        return {"lines": ["test"]}
    async def paid(*args, **kwargs):
        raise AssertionError("Paid model must not be used")
    monkeypatch.setattr(ai, "_ask", gemini)
    monkeypatch.setattr(ai, "_ask_beat", beat)
    monkeypatch.setattr(ai, "_ask_lumean", paid)
    async def run():
        with ai.narrator_route() as report:
            assert await ai._with_reserve("key", [{"text": "test"}], "test", allow_paid=False) == {"lines": ["test"]}
            assert report["model"] == "test-free"
        assert ai._narrator_context.get() is None
    asyncio.run(run())

def test_narrator_pronunciation_uses_longer_budget(monkeypatch):
    monkeypatch.setattr(daily, "_spoken_cache", lambda: {})
    monkeypatch.setattr(daily, "_save_spoken_cache", lambda cache: None)
    async def spoken(texts, **kwargs):
        assert kwargs["allow_paid"] is False
        ai._narrator_context.get()["model"] = "mock-free"
        return texts
    async def accent(texts):
        return texts
    monkeypatch.setattr(ai, "spoken_form", spoken)
    monkeypatch.setattr(daily, "_accent", accent)
    notices = []
    result = asyncio.run(daily.spoken_lines(["Привет."], careful=True, ai_timeout=20, notices=notices))
    assert result == ["Привет."]
    assert any("mock-free" in note for note in notices)
