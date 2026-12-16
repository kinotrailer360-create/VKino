import asyncio
from shorts import ai, daily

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
    result = asyncio.run(daily.spoken_lines(["Привет Example."], careful=True, ai_timeout=20, notices=notices))
    assert result == [daily.pronounce.plain_russian("Привет Example.")]
    assert any("mock-free" in note for note in notices)


def test_pronunciation_batches_preserve_partial_results(monkeypatch):
    cache = {}
    saved = []
    calls = []
    monkeypatch.setattr(daily, "_spoken_cache", lambda: cache)
    monkeypatch.setattr(daily, "_save_spoken_cache", lambda value: saved.append(dict(value)))
    monkeypatch.setattr(daily.pronounce, "apply", lambda text: text)
    monkeypatch.setattr(daily.pronounce, "dates", lambda text: text)
    monkeypatch.setattr(daily.pronounce, "numbers", lambda text: text)
    monkeypatch.setattr(daily.pronounce, "plain_russian", lambda text: text)
    monkeypatch.setattr(daily, "_speakable", lambda text: text)
    monkeypatch.setattr(daily, "_keep_spoken_emphasis", lambda source, spoken: spoken)

    async def spoken(texts, **kwargs):
        assert kwargs["allow_paid"] is False
        calls.append(texts)
        assert sum(len(t) + 16 for t in texts) <= 550
        if len(calls) == 2:
            return None
        ai._narrator_context.get()["model"] = "mock-free"
        return [t + "!" for t in texts]

    async def accent(texts):
        return texts

    monkeypatch.setattr(ai, "spoken_form", spoken)
    monkeypatch.setattr(daily, "_accent", accent)
    lines = [str(i) + " " + "слово " * 35 for i in range(6)]
    notices = []
    result = asyncio.run(daily.spoken_lines(lines, careful=True, ai_timeout=120, notices=notices))
    assert len(calls) == 3
    assert result == [t + "!" if i not in (2, 3) else t for i, t in enumerate(lines)]
    assert len(cache) == 4
    assert len(saved) == 1
    assert any("4 из 6" in note for note in notices)
    assert any("mock-free" in note for note in notices)
