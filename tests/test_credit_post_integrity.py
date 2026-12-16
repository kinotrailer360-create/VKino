"""Regression tests: Telegram crop safety and source-locked actor credits."""
import ast
import asyncio
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image, ImageDraw
from shorts import postcard

ROOT = Path(__file__).resolve().parents[1]
TITLES = ["ДЖУЛИАННА МУР", "KINGSMAN: ЗОЛОТОЕ КОЛЬЦО",
          "ГОЛОДНЫЕ ИГРЫ: СОЙКА-ПЕРЕСМЕШНИЦА. ЧАСТЬ 1",
          "ПАРК ЮРСКОГО ПЕРИОДА: ЗАТЕРЯННЫЙ МИР",
          "ГОЛОДНЫЕ ИГРЫ: СОЙКА-ПЕРЕСМЕШНИЦА. ЧАСТЬ 2"]

class CreditPostTests(unittest.TestCase):
    def test_title_and_metadata_fit_album(self):
        d = ImageDraw.Draw(Image.new("RGB", (1080, 1350)))
        for title in TITLES:
            f, rows = postcard._title_font(d, title)
            self.assertEqual(" ".join(rows), title)
            self.assertLessEqual(len(rows), 3)
            for row in rows:
                box = d.textbbox((540, 0), row, font=f, anchor="mt", stroke_width=2)
                self.assertGreaterEqual(box[0], postcard.SAFE_X)
                self.assertLessEqual(box[2], postcard.W - postcard.SAFE_X)
            blocks, y = postcard._card_text(d, title, "Сегодня 66 лет",
                "Известна по: «Голодные игры: Сойка-пересмешница. Часть 1», «Всё ещё Элис»", "")
            self.assertGreater(y, 400)
            for f, rows, _, stroke in blocks:
                for row in rows:
                    self.assertLessEqual(postcard._measure(d, row, f, stroke), postcard.SAFE_W)
            card = postcard.make_post_card(Image.new("RGB", (800, 1200), (100, 90, 60)), title,
                                          1, 7, 7.9, "TMDB", 2014, extra="Роль: Альма Койн")
            self.assertEqual(card.size, (1080, 1350))
        f, rows = postcard._title_font(d, "А" * 1000)
        self.assertTrue(all(postcard._measure(d, row, f, 2) <= postcard.SAFE_W for row in rows))

    def test_role_is_exact_and_cards_match_post(self):
        # Load the three pure/async helpers without starting Telegram or the scheduler.
        source = (ROOT / "bot.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        from typing import Any
        nodes = [n for n in tree.body if getattr(n, "name", "") in
                 {"_credit_post_role", "_credit_post_text", "_credit_post_cards"}]
        images = AsyncMock(side_effect=[Image.new("RGB", (60, 90)), None, Image.new("RGB", (60, 90))])
        ns = dict(Any=Any, Path=Path, re=re, asyncio=asyncio, _image=images,
                  shorts_daily=SimpleNamespace(tmdb=SimpleNamespace(IMG="https://image.tmdb.org/t/p/"), MIN_RATING=5),
                  shorts_postcard=postcard)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<helpers>", "exec"), ns)
        role = ns["_credit_post_role"]
        self.assertEqual(role({"character": "Maude Lebowski"}), "Maude Lebowski")
        self.assertEqual(role({"character": "Альма Койн"}), "Альма Койн")
        self.assertEqual(role({"character": ""}), "")
        self.assertEqual(role({"job": "Director", "character": "Fake"}), "")
        def item(t, p, role):
            return dict(title=t, poster=p, year="2014", role=role, rating=7.0)
        items = [item("Первый", "/a.jpg", "Alice"), item("Нет фото", "/missing.jpg", ""),
                 item("Второй", "/b.jpg", "Alma Coin"), item("Дубликат", "/a.jpg", "")]
        with tempfile.TemporaryDirectory() as tmp:
            selected, cards, post = asyncio.run(ns["_credit_post_cards"](items, Path(tmp), "ДР", "Фильмы:", "❤️"))
            self.assertEqual([x["title"] for x in selected], ["Первый", "Второй"])
            self.assertEqual(len(cards), 2)
            self.assertIn("Alice", post)
            self.assertIn("Alma Coin", post)
            self.assertNotIn("Нет фото", post)
            self.assertNotIn("Дубликат", post)
            self.assertTrue(all(x.exists() for x in cards))
        for name in ("make_birthday_post", "make_actor_post", "make_birthdays_post"):
            n = next(n for n in tree.body if getattr(n, "name", "") == name)
            self.assertNotIn("write_styled_post", ast.unparse(n))

if __name__ == "__main__":
    unittest.main()
