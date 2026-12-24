"""Regression tests for the channel's Guess the Film quiz."""
import ast
import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

def helpers(source, picks, validator):
    tree = ast.parse(source)
    nodes = [n for n in tree.body if getattr(n, "name", "") in {"_quiz_from_kp", "_quiz_from_tmdb"}]
    images = [Image.new("RGB", (1280,720), "red")]
    def film(i, name, country):
        return {"id":i, "name":name, "countries":[{"name":country}], "genres":[{"name":"драма"}]}
    films = [film(1,"Российский","Россия"), film(2,"Зарубежный","США"),
             film(3,"Другой","США"), film(4,"Третий","Франция"), film(5,"Четвёртый","Канада")]
    ns = dict(Any=Any, Path=Path, Image=Image, random=SimpleNamespace(shuffle=lambda rows: None), logging=__import__("logging"),
              _popular_films=AsyncMock(return_value=films), kp=SimpleNamespace(_get=AsyncMock(side_effect=lambda path: films[int(path.rsplit("/", 1)[1])-1])),
              _frames=AsyncMock(return_value=images), _quiz_source_frames=AsyncMock(return_value=images), _quiz_frame=AsyncMock(return_value=validator),
              shorts_daily=SimpleNamespace(_genres=lambda x:["драма"], _title=lambda x:x["name"]),
              shorts_quiz_frame=SimpleNamespace(is_domestic=picks.is_domestic,
                      catalog_pool=AsyncMock(return_value=films)), GEMINI_API_KEY="")
    exec(compile(ast.Module(body=nodes,type_ignores=[]), "<quiz>", "exec"), ns)
    return ns, images

class QuizIntegrationTest(unittest.TestCase):
    def setUp(self):
        src = (ROOT / "bot.py").read_text(encoding="utf-8")
        try:
            from shorts import quiz_frame
        except ImportError:
            quiz_frame = SimpleNamespace(VerificationUnavailable=RuntimeError,
                                         is_domestic=lambda r:r["countries"][0]["name"]=="Россия")
        self.src, self.policy = src, quiz_frame

    def test_foreign_only_default(self):
        ns, _ = helpers(self.src, self.policy, Image.new("RGB",(1280,720)))
        self.assertEqual(asyncio.run(ns["_quiz_from_kp"](set(), Path("/tmp")))[1], "Зарубежный")

    def test_no_poster_fallback(self):
        ns, images = helpers(self.src, self.policy, None)
        self.assertIsNone(asyncio.run(ns["_quiz_from_kp"](set(), Path("/tmp"))))

class QuizPolicyTest(unittest.TestCase):
    def test_domestic_country_and_ratio(self):
        from shorts import quiz_frame
        self.assertTrue(quiz_frame.is_domestic({"countries":[{"name":"Россия"}]}))
        self.assertTrue(quiz_frame.is_domestic({"origin_country":["SU"]}))
        self.assertFalse(quiz_frame.is_domestic({"original_language":"ja"}))
        self.assertIsNone(quiz_frame.is_domestic({}))
        self.assertEqual(sum(quiz_frame.domestic_slot(i/100) for i in range(100)), 15)

    def test_strict_source_type_and_film_id(self):
        from shorts import quiz_frame
        good = {"type":"screenshot","movieId":42,"url":"https://example.com/scene.jpg"}
        rows = [good, {**good,"type":"poster","url":"https://example.com/poster.jpg"},
                {**good,"movieId":43,"url":"https://example.com/other.jpg"}]
        self.assertEqual(quiz_frame.typed_urls({"docs":rows},42,"screenshot"), [good["url"]])
        cache = SimpleNamespace(_get=AsyncMock(return_value={"docs":rows}), unofficial=None)
        self.assertEqual(asyncio.run(quiz_frame.source_urls(cache,42)), [good["url"]])

    def test_invalid_or_empty_shortlist_never_selects_first(self):
        from shorts import quiz_frame
        self.assertIsNone(quiz_frame.choose_index({"stills":[]}, 3))
        self.assertEqual(quiz_frame.choose_index({"stills":[2,1]}, 3), 2)
        for bad in (None, {}, {"stills":["1"]}, {"stills":[True]}, {"stills":[4]}):
            with self.assertRaises(quiz_frame.VerificationUnavailable):
                quiz_frame.choose_index(bad, 3)

    def test_visual_check_selects_only_reviewed_image(self):
        from shorts import ai, quiz_frame
        poster = Image.new("RGB",(1280,720),"red")
        frame = Image.new("RGB",(1280,720),"green")
        with patch.object(ai, "_with_reserve", new=AsyncMock(return_value={"stills":[1]})) as mocked:
            self.assertIs(asyncio.run(quiz_frame.choose("", [poster, frame], "Фильм")), frame)
            self.assertFalse(mocked.call_args.kwargs["allow_paid"])
            self.assertTrue(mocked.call_args.kwargs["vision_only"])
        with patch.object(ai, "_with_reserve", new=AsyncMock(return_value={"stills":[]})):
            self.assertIsNone(asyncio.run(quiz_frame.choose("", [poster, frame], "Фильм")))
        with patch.object(ai, "_with_reserve", new=AsyncMock(side_effect=RuntimeError("provider unavailable"))):
            with self.assertRaises(quiz_frame.VerificationUnavailable):
                asyncio.run(quiz_frame.choose("", [poster], "Фильм"))
        self.assertIsNone(asyncio.run(quiz_frame.choose("", [Image.new("RGB",(700,1200))], "Фильм")))

if __name__ == "__main__":
    unittest.main()
