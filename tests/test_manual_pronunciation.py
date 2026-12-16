import asyncio
from shorts import daily, pronounce


def test_pipe_and_old_broken_dictionary():
    assert pronounce.parse_pairs("/say году=году́ | Рамбо=Рамбо́ | выглядит=вы́глядит") == [
        ("году", "году́"), ("Рамбо", "Рамбо́"), ("выглядит", "вы́глядит")]
    assert pronounce.repair({"| Рамбо": "Рамбо́ |", "/say выглядит": "вы́глядит",
                             "отправляются": "отправляЯются"}) == {
        "Рамбо": "Рамбо́", "выглядит": "вы́глядит", "отправляются": "отправля́ются"}
    assert pronounce.repair({"| Рамбо": "Ра́мбо |", "Рамбо": "Рамбо́"}) == {"Рамбо": "Рамбо́"}


def test_manual_overrides_wrong_accents(monkeypatch):
    monkeypatch.setattr(pronounce, "CUSTOM", {"году": "году́", "Рамбо": "Рамбо́",
                                           "выглядит": "вы́глядит", "события": "собы́тия"})
    assert pronounce.apply("В том го́ду Ра́мбо выгляди́т; со́бытия.") == "В том году́ Рамбо́ вы́глядит; собы́тия."


def test_russian_guard():
    source = "В том году́ Рамбо́ вы́глядит Example 42."
    assert pronounce.preserve_prepared_russian(source, "В то́м го́ду Ра́мбо выгляди́т Экзампл со́рок два́.") == (
        "В том году́ Рамбо́ вы́глядит Экзампл сорок два.")
    assert pronounce.preserve_prepared_russian(source, "В том году́ Рэмбо выглядит.") == source


def test_russian_skips_ai_and_keeps_manual(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "SPOKEN_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(pronounce, "CUSTOM", {"году": "году́", "Рамбо": "Рамбо́", "выглядит": "вы́глядит"})
    monkeypatch.setattr(daily, "stress_mode", "names")
    monkeypatch.setattr(daily, "stress_style", "caps")
    async def forbidden(*args, **kwargs):
        raise AssertionError("Готовый русский текст не должен отправляться в ИИ")
    monkeypatch.setattr(daily.ai, "spoken_form", forbidden)
    notices = []
    result = asyncio.run(daily.spoken_lines(["В том году Рамбо выглядит."], careful=True, ai_timeout=20, notices=notices))
    assert result == ["В том году́ Рамбо́ вы́глядит."]
    assert daily._for_lumean(result[0]) == "В том годУ РамбО вЫглядит."
    assert any("ручные ударения сохранены" in n for n in notices)


def test_mixed_text_preserves_manual_on_fresh_and_cached_ai(monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "SPOKEN_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(pronounce, "CUSTOM", {"году": "году́", "Рамбо": "Рамбо́", "выглядит": "вы́глядит"})
    monkeypatch.setattr(daily, "stress_mode", "names")
    calls = []
    async def fake(texts, **kwargs):
        calls.append(texts)
        return ["В то́м го́ду Ра́мбо выгляди́т Экзампл."]
    monkeypatch.setattr(daily.ai, "spoken_form", fake)
    args = ["В том году Рамбо выглядит Example."]
    want = ["В том году́ Рамбо́ вы́глядит Экзампл."]
    assert asyncio.run(daily.spoken_lines(args)) == want
    assert asyncio.run(daily.spoken_lines(args)) == want
    assert len(calls) == 1
