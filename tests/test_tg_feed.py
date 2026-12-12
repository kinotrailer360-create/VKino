from datetime import datetime, timezone, timedelta
import asyncio
from shorts import tg_feed as f

TEXT = "Доктор Дум ищет силу Ванды и пытается изменить судьбу мультивселенной, но для этого ему нужно найти источник магии."

def test_editorial():
    assert f.similarity(TEXT, TEXT+" #новости") == 1
    assert f.similarity("коротко", "коротко") is None
    assert f.classify("#теории Почему Дум вернулся?") == "theory"
    assert f.classify("","video") == "video"
    assert "не оценка алгоритма" in f.review(TEXT,[TEXT])
    assert "100%" in f.review(TEXT,[TEXT])
    assert "Текст не найден" in f.review("",[])

def test_manual_age_and_missing_values():
    class Pool:
        written = None
        async def fetchrow(self,*args):
            return {"published_at":datetime.now(timezone.utc)-timedelta(hours=24,minutes=5)}
        async def execute(self,sql,*args):
            self.written=args
    async def run():
        pool=Pool()
        await f.manual_sample(pool,"@Channel",42,24,500,None,0)
        assert pool.written==("@channel",42,24,500,None,0)
        for hour,views in [(6,500),(24,-1),(2,500)]:
            try:
                await f.manual_sample(pool,"@Channel",42,hour,views,None,None)
            except ValueError:
                pass
            else:
                raise AssertionError("invalid input accepted")
    asyncio.run(run())

def test_report_missing_is_not_zero():
    class Pool:
        async def fetch(self,*args):
            return [{"category":"news","views":None,"subscribers":1500,"reactions":None,"forwards":None},
                    {"category":"news","views":300,"subscribers":1500,"reactions":0,"forwards":None}]
    text=asyncio.run(f.report(Pool(),"@Channel"))
    assert "замеры 1/2" in text
    assert "медиана просмотров 300" in text
    assert "реакции/1000 0.0" in text
    assert "пересылки/1000 —" in text

def test_sql_schema_and_window():
    assert "PRIMARY KEY(channel,message_id,hour)" in f.SQL
    assert f.HOURS == (1,6,24,48)
    assert f.WINDOW_MINUTES == 30
