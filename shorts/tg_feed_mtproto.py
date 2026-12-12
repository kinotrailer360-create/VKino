"""Read-only MTProto metrics using the existing bot identity, never a user session."""
from __future__ import annotations

import asyncio
import logging
import os
import time

log = logging.getLogger(__name__)
_client = None
_next_attempt = 0.0
_lock = asyncio.Lock()

SQL = """
ALTER TABLE tg_feed_samples ADD COLUMN IF NOT EXISTS mtproto_at TIMESTAMPTZ;
"""

def configured() -> bool:
    return bool(os.getenv("TG_FEED_API_ID", "").isdigit()
                and os.getenv("TG_FEED_API_HASH") and os.getenv("BOT_TOKEN"))

def counter(value):
    return value if type(value) is int and value >= 0 else None

def extract(message):
    """Missing TL fields remain unknown; never invent zero."""
    if message is None or not getattr(message, "id", None):
        return None
    views = counter(getattr(message, "views", None))
    forwards = counter(getattr(message, "forwards", None))
    results = getattr(getattr(message, "reactions", None), "results", None)
    counts = [counter(getattr(r, "count", None)) for r in results] if results is not None else None
    reactions = sum(counts) if counts is not None and all(x is not None for x in counts) else None
    if views is None and forwards is None and reactions is None:
        return None
    return views, reactions, forwards

async def _connect():
    global _client
    from telethon import TelegramClient
    from telethon.sessions import MemorySession
    if _client is not None and _client.is_connected():
        return _client
    if _client is not None:
        await _client.disconnect()
    client = TelegramClient(MemorySession(), int(os.environ["TG_FEED_API_ID"]),
                            os.environ["TG_FEED_API_HASH"], receive_updates=False,
                            timeout=10, connection_retries=0, request_retries=0,
                            flood_sleep_threshold=0)
    try:
        await client.connect()
        await client.sign_in(bot_token=os.environ["BOT_TOKEN"].strip())
        me = await client.get_me()
        if not me or not me.bot:
            raise RuntimeError("MTProto must use bot identity")
    except BaseException:
        await client.disconnect()
        raise
    _client = client
    return client

async def read_messages(channel: str, ids: list[int]):
    """channels.getMessages, no view increment, no read acknowledgement."""
    client = await _connect()
    # An explicit ID list uses the channel getMessages RPC, not getHistory.
    messages = await client.get_messages(channel, ids=ids)
    return {m.id: m for m in messages if m is not None and getattr(m, "id", None) in ids}

async def collect(pool, channel: str, reader=read_messages) -> int:
    global _next_attempt
    if not configured() or time.monotonic() < _next_attempt or _lock.locked():
        return 0
    async with _lock:
        rows = await pool.fetch("""
            SELECT p.message_id,h.hour
            FROM tg_feed_posts p CROSS JOIN unnest(ARRAY[1,6,24,48]) AS h(hour)
            LEFT JOIN tg_feed_samples s ON s.channel=p.channel AND s.message_id=p.message_id AND s.hour=h.hour
            WHERE p.channel=$1 AND s.mtproto_at IS NULL AND s.manual_at IS NULL
              AND NOW() >= p.published_at + make_interval(hours=>h.hour)
              AND NOW() <= p.published_at + make_interval(hours=>h.hour,mins=>30)
            ORDER BY p.published_at LIMIT 50
            """,channel.lower())
        if not rows:
            return 0
        ids = list(dict.fromkeys(r["message_id"] for r in rows))
        try:
            messages = await asyncio.wait_for(reader(channel,ids),timeout=25)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Respect FloodWait; never log auth credentials or exception payload.
            wait = getattr(exc,"seconds",0)
            _next_attempt = time.monotonic() + max(300, wait if isinstance(wait,int) else 0)
            log.warning("MTProto metrics unavailable: %s", type(exc).__name__)
            return 0
        written = 0
        for row in rows:
            mid, hour = row["message_id"], row["hour"]
            m = messages.get(mid)
            values = extract(m)
            if values is None:
                continue
            # Recheck the window at write time. Manual input has priority.
            result = await pool.execute("""
                INSERT INTO tg_feed_samples(channel,message_id,hour,views,reactions,forwards,mtproto_at)
                SELECT $1,$2,$3,$4,$5,$6,NOW() FROM tg_feed_posts
                WHERE channel=$1 AND message_id=$2
                  AND NOW() BETWEEN published_at+make_interval(hours=>$3)
                                AND published_at+make_interval(hours=>$3,mins=>30)
                ON CONFLICT(channel,message_id,hour) DO UPDATE SET
                  views=EXCLUDED.views,reactions=EXCLUDED.reactions,forwards=EXCLUDED.forwards,
                  mtproto_at=EXCLUDED.mtproto_at
                WHERE tg_feed_samples.manual_at IS NULL AND tg_feed_samples.mtproto_at IS NULL
                """,channel.lower(),mid,hour,*values)
            if result == "INSERT 0 1":
                written += 1
        # Avoid hammering the RPC if Telegram returns incomplete/deleted messages.
        _next_attempt = time.monotonic() + (60 if written == len(rows) else 300)
        return written
