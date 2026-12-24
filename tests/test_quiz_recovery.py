import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from shorts import quiz_frame

def movie(mid,country="США",tmdb=None,imdb=None):
    return {"id":mid,"name":str(mid),"countries":[{"name":country}],"externalId":{"tmdb":tmdb,"imdb":imdb}}

class QuizRecoveryTest(unittest.TestCase):
    def test_used_first_page_moves_to_cursor(self):
        fetch=AsyncMock(side_effect=[{"docs":[movie(1),movie(2)],"next":"second","hasNext":True},
                                     {"docs":[movie(3),movie(4),movie(5),movie(6)],"hasNext":False}])
        rows=asyncio.run(quiz_frame.catalog_pool(fetch,{"1","2"},False))
        self.assertIn(3,[r["id"] for r in rows])
        self.assertEqual(fetch.call_args_list[1].kwargs["next"],"second")
        self.assertNotIn("page",fetch.call_args_list[0].kwargs)

    def test_verify_exact_imdb_when_primary_is_unavailable(self):
        kp=SimpleNamespace(_get=AsyncMock(side_effect=RuntimeError("quota")),
            unofficial=SimpleNamespace(_fetch=AsyncMock(return_value={"items":[{"kinopoiskId":5}]}),
                get=AsyncMock(return_value=movie(5,imdb="tt1234567"))))
        row={"id":123,"title":"Film"}
        lookup=AsyncMock(return_value="tt1234567")
        result=asyncio.run(quiz_frame.resolve_tmdb(kp,row,set(),lookup))
        self.assertEqual(result["id"],5)
        self.assertEqual(kp.unofficial._fetch.call_args.kwargs["imdbId"],"tt1234567")
        kp.unofficial.get=AsyncMock(return_value=movie(5,imdb="tt7654321"))
        self.assertIsNone(asyncio.run(quiz_frame.resolve_tmdb(kp,row,set(),lookup)))

    def test_list_match_with_missing_external_id_reads_details(self):
        kp=SimpleNamespace(_get=AsyncMock(side_effect=[{"docs":[{"id":8}]},movie(8,tmdb=123)]),unofficial=None)
        result=asyncio.run(quiz_frame.resolve_tmdb(kp,{"id":123,"title":"Film"},set(),AsyncMock()))
        self.assertEqual(result["id"],8)

if __name__=="__main__":
    unittest.main()
