import asyncio
import unittest
from unittest.mock import AsyncMock

from shorts import feed_guard


class FeedGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_paginates_and_keeps_short_captions(self):
        now = 1760000000
        def post(i, hours, text):
            return {"url": f"https://t.me/KinoMir360/{i}", "time": now-hours*3600, "text": text}
        fetch = AsyncMock(side_effect=[
            [post(105, 2, "Новый пост"), post(104, 8, "Первый кадр Асоки")],
            [post(103, 27, "Трейлер Зельды"), post(102, 52, "Новая оценка фильма")],
            [post(101, 83, "Ванда в интервью Руссо"), post(100, 97, "Старый пост")],
        ])
        result = await feed_guard.collect(fetch, now=now)
        self.assertEqual([p["url"].split("/")[-1] for p in result], ["105","104","103","102","101"])
        self.assertEqual([c.args[0] for c in fetch.await_args_list], [0,104,102])

    async def test_failed_or_repeating_page_is_not_success(self):
        p = {"url":"https://t.me/KinoMir360/9","time":1760000000,"text":"новость"}
        with self.assertRaises(feed_guard.FeedUnavailable):
            await feed_guard.collect(AsyncMock(side_effect=[[p], RuntimeError("offline")]), now=1760000000)
        with self.assertRaises(feed_guard.FeedUnavailable):
            await feed_guard.collect(AsyncMock(return_value=[p]), now=1760000000)
        with self.assertRaises(feed_guard.FeedUnavailable):
            await feed_guard.collect(AsyncMock(return_value=[]), now=1760000000)

    async def test_novelty_blocks_duplicates_and_allows_material_update(self):
        feed = [{"text":"Вышел первый тизер Асоки", "url":"https://t.me/KinoMir360/1"}]
        ask = AsyncMock(return_value={"decisions":[{"id":1,"status":"duplicate"},{"id":2,"status":"new"}]})
        result = await feed_guard.new_indices(["Ahsoka first teaser released", "Асока: объявлена дата премьеры"], feed, ask)
        self.assertEqual(result, [1])
        prompt = ask.await_args.args[0]
        self.assertIn("Вышел первый тизер Асоки", prompt)
        self.assertIn("Ahsoka first teaser released", prompt)

    async def test_exact_repeat_needs_no_ai(self):
        feed = [{"text":"Новый постер «Асоки»!", "url":"https://t.me/KinoMir360/5"}]
        ask = AsyncMock(side_effect=AssertionError("not needed"))
        self.assertEqual(await feed_guard.new_indices(["НОВЫЙ ПОСТЕР АСОКИ"], feed, ask), [])
        ask.assert_not_awaited()

    async def test_missing_verdict_fails_closed(self):
        feed = [{"text":"Часть 3 Дюны получила A-", "url":"https://t.me/KinoMir360/1"}]
        for verdict in [None, {"decisions":[]}, {"decisions":[{"id":1,"status":"new"},{"id":1,"status":"new"}]}]:
            with self.assertRaises(feed_guard.FeedUnavailable):
                await feed_guard.new_indices(["Рейтинг Дюны", "Новость 2"], feed, AsyncMock(return_value=verdict))

    async def test_batches_cover_older_posts(self):
        feed = [{"text":str(i)+" x"*200, "url":f"https://t.me/KinoMir360/{i}"} for i in range(25)]
        ask = AsyncMock(side_effect=[{"decisions":[{"id":1,"status":"new"}]}, {"decisions":[{"id":1,"status":"duplicate"}]}])
        self.assertEqual(await feed_guard.new_indices(["Повтор из старой страницы"], feed, ask), [])
        self.assertEqual(ask.await_count, 2)
