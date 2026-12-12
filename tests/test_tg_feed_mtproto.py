from types import SimpleNamespace as NS
import asyncio
from shorts import tg_feed_mtproto as m

def test_missing_fields_and_reactions():
    assert m.extract(None) is None
    assert m.extract(NS(id=9)) is None
    assert m.extract(NS(id=9,views=0,forwards=0)) == (0,None,0)
    assert m.extract(NS(id=9,views=123,forwards=2,reactions=NS(results=[NS(count=4),NS(count=3)]))) == (123,7,2)
    assert m.extract(NS(id=9,views=1,reactions=NS(results=[NS(count=-1)]))) == (1,None,None)

def test_collector_batch_and_unknown(monkeypatch=None):
    original, old_wait = m.configured, m._next_attempt
    m.configured = lambda: True
    m._next_attempt = 0
    class Pool:
        writes = []
        async def fetch(self,sql,*args):
            assert "s.manual_at IS NULL" in sql
            return [{"message_id":7,"hour":1},{"message_id":8,"hour":6}]
        async def execute(self,sql,*args):
            assert "tg_feed_samples.manual_at IS NULL" in sql
            assert "NOW() BETWEEN" in sql
            self.writes.append(args)
            return "INSERT 0 1"
    async def reader(channel,ids):
        assert ids == [7,8]
        return {7:NS(id=7,views=100,forwards=2)}
    try:
        pool=Pool()
        assert asyncio.run(m.collect(pool,"@KinoMir360",reader)) == 1
        assert pool.writes == [("@kinomir360",7,1,100,None,2)]
    finally:
        m.configured, m._next_attempt = original, old_wait

def test_flood_wait():
    original, old_wait = m.configured, m._next_attempt
    m.configured=lambda: True
    m._next_attempt=0
    class Pool:
        async def fetch(self,*args):
            return [{"message_id":7,"hour":1}]
        async def execute(self,*args):
            raise AssertionError("failed request must not save counters")
    class Flood(Exception):
        seconds=900
    async def reader(*args):
        raise Flood()
    try:
        import time
        assert asyncio.run(m.collect(Pool(),"@KinoMir360",reader)) == 0
        assert m._next_attempt >= time.monotonic()+895
    finally:
        m.configured,m._next_attempt=original,old_wait
