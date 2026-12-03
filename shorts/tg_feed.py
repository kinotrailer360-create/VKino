"""Editorial checks and honest Telegram feed measurements (not a ranking predictor)."""
from __future__ import annotations

import html
import re
from collections import defaultdict
from datetime import datetime, timezone
from statistics import median

HOURS = (1, 6, 24, 48)
WINDOW_MINUTES = 30
SQL = """
CREATE TABLE IF NOT EXISTS tg_feed_posts (
    channel TEXT NOT NULL, message_id BIGINT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL, body TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'unknown', media TEXT NOT NULL DEFAULT 'unknown',
    PRIMARY KEY (channel,message_id)
);
CREATE TABLE IF NOT EXISTS tg_feed_samples (
    channel TEXT NOT NULL, message_id BIGINT NOT NULL, hour INT NOT NULL CHECK(hour IN (1,6,24,48)),
    subscribers BIGINT CHECK(subscribers >= 0), subscribers_at TIMESTAMPTZ,
    views BIGINT CHECK(views >= 0), reactions BIGINT CHECK(reactions >= 0),
    forwards BIGINT CHECK(forwards >= 0), manual_at TIMESTAMPTZ,
    PRIMARY KEY(channel,message_id,hour),
    FOREIGN KEY(channel,message_id) REFERENCES tg_feed_posts(channel,message_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tg_feed_pub ON tg_feed_posts(channel,published_at);
"""

LABELS = {"news": "Новости", "theory": "Теории", "analysis": "Разборы",
          "facts": "Факты / история", "list": "Подборки", "video": "Видео",
          "other": "Другое", "unknown": "Не классифицировано"}

def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]*>", " ", text or ""))
    lines = [s for s in text.splitlines()
             if not re.match(r"\s*(?:[❤️🔥📤👍]+|🎬\s*KinoMir360\b)", s, re.I)]
    return re.sub(r"https?://\S+|#\w+", " ", "\n".join(lines)).strip()

def tokens(text: str) -> list[str]:
    return re.findall(r"[a-zа-я0-9]+", clean(text).lower().replace("ё", "е"))

def similarity(a: str, b: str) -> float | None:
    a, b = tokens(a), tokens(b)
    if min(len(a), len(b)) < 12:
        return None
    x, y = set(zip(a, a[1:], a[2:])), set(zip(b, b[1:], b[2:]))
    return len(x & y) / len(x | y)

def classify(text: str, media: str = "unknown") -> str:
    if not text.strip():
        return "video" if media == "video" else "unknown"
    t = text.lower().replace("ё", "е")
    for kind, pattern in (
        ("theory", r"#теори\w*|\bтеория\b|предполагаем|возможно,.*дум"),
        ("analysis", r"#разбор\w*|разбор|покадрово|скрыты[ехя] детал|что скрывает"),
        ("facts", r"#факты\b|#этотденьвкино\b|история персонажа|в комиксах"),
        ("list", r"#подборк\w*|что посмотреть|подборка"),
        ("news", r"#новости\b|официально|анонсировал|сообщает|вышел трейлер"),
    ):
        if re.search(pattern, t):
            return kind
    return "video" if media == "video" else "other"

def review(text: str, previous: list[str], media: str = "unknown") -> str:
    words = tokens(text)
    scores = [v for old in previous if (v := similarity(text, old)) is not None]
    lines = ["Редакционная проверка (не оценка алгоритма Telegram).",
             f"Рубрика: {LABELS[classify(text, media)]} · слов: {len(words)}."]
    if scores:
        best = max(scores)
        lines.append(f"Максимальное текстовое совпадение с историей: {best:.0%}.")
        if best >= .45:
            lines.append("Проверь повтор: добавь новую информацию или собственный анализ.")
    else:
        lines.append("Недостаточно текста или истории для сравнения.")
    if len(words) < 25:
        lines.append("Короткий текст: проверь, понятен ли контекст незнакомому читателю.")
    if not text.strip():
        lines.append("Текст не найден; оценить содержание нельзя.")
    elif len(clean(text).splitlines()[0:1]) and len(clean(text).splitlines()[0]) > 120:
        lines.append("Проверь первую строку: возможно, её стоит сократить.")
    lines.append("Вручную проверь первоисточник, факты, соответствие визуала и маркировку слухов.")
    return "\n".join(lines)

async def register(pool, channel: str, message_id: int, published_at: datetime,
                   body: str = "", media: str = "unknown") -> None:
    await pool.execute("""
        INSERT INTO tg_feed_posts(channel,message_id,published_at,body,category,media)
        VALUES($1,$2,$3,$4,$5,$6)
        ON CONFLICT(channel,message_id) DO UPDATE SET
          body=CASE WHEN EXCLUDED.body<>'' THEN EXCLUDED.body ELSE tg_feed_posts.body END,
          category=CASE WHEN EXCLUDED.body<>'' OR tg_feed_posts.category='unknown'
                        THEN EXCLUDED.category ELSE tg_feed_posts.category END,
          media=CASE WHEN EXCLUDED.media<>'unknown' THEN EXCLUDED.media ELSE tg_feed_posts.media END
        """, channel.lower(), message_id, published_at, body, classify(body,media), media)

async def history(pool, channel: str) -> list[str]:
    rows = await pool.fetch("""SELECT body FROM tg_feed_posts WHERE channel=$1 AND body<>''
        AND published_at > NOW()-INTERVAL '30 days' ORDER BY published_at DESC LIMIT 100""", channel.lower())
    return [r["body"] for r in rows]

async def sample_subscribers(pool, bot, channel: str) -> int:
    rows = await pool.fetch("""
        SELECT p.message_id,h.hour FROM tg_feed_posts p CROSS JOIN unnest(ARRAY[1,6,24,48]) AS h(hour)
        LEFT JOIN tg_feed_samples s ON s.channel=p.channel AND s.message_id=p.message_id AND s.hour=h.hour
        WHERE p.channel=$1 AND s.subscribers IS NULL
          AND NOW() >= p.published_at + make_interval(hours=>h.hour)
          AND NOW() <= p.published_at + make_interval(hours=>h.hour,mins=>30)
        LIMIT 100""", channel.lower())
    if not rows:
        return 0
    count = await bot.get_chat_member_count(channel)
    async with pool.acquire() as conn:
        async with conn.transaction():
            for row in rows:
                await conn.execute("""
                    INSERT INTO tg_feed_samples(channel,message_id,hour,subscribers,subscribers_at)
                    VALUES($1,$2,$3,$4,NOW()) ON CONFLICT(channel,message_id,hour)
                    DO UPDATE SET subscribers=EXCLUDED.subscribers,subscribers_at=EXCLUDED.subscribers_at
                    WHERE tg_feed_samples.subscribers IS NULL
                    """,channel.lower(),row["message_id"],row["hour"],count)
    return len(rows)

async def manual_sample(pool, channel: str, mid: int, hour: int, views: int,
                        reactions: int | None, forwards: int | None) -> None:
    if hour not in HOURS or min(v for v in (views,reactions,forwards) if v is not None) < 0:
        raise ValueError("Неверные показатели.")
    post = await pool.fetchrow("SELECT published_at FROM tg_feed_posts WHERE channel=$1 AND message_id=$2",
                               channel.lower(),mid)
    if not post:
        raise ValueError("Пост не зарегистрирован.")
    age = (datetime.now(timezone.utc)-post["published_at"]).total_seconds()/3600
    if not hour <= age <= hour + WINDOW_MINUTES/60:
        raise ValueError("Вводи текущие счётчики в течение 30 минут после выбранной контрольной точки.")
    await pool.execute("""
        INSERT INTO tg_feed_samples(channel,message_id,hour,views,reactions,forwards,manual_at)
        VALUES($1,$2,$3,$4,$5,$6,NOW()) ON CONFLICT(channel,message_id,hour)
        DO UPDATE SET views=EXCLUDED.views,reactions=EXCLUDED.reactions,forwards=EXCLUDED.forwards,
                      manual_at=EXCLUDED.manual_at
        """,channel.lower(),mid,hour,views,reactions,forwards)

async def report(pool, channel: str) -> str:
    rows = await pool.fetch("""
        SELECT p.category,s.views,s.subscribers,s.reactions,s.forwards,s.mtproto_at,s.manual_at
        FROM tg_feed_posts p LEFT JOIN tg_feed_samples s
        ON p.channel=s.channel AND p.message_id=s.message_id AND s.hour=24
        WHERE p.channel=$1 AND p.published_at BETWEEN NOW()-INTERVAL '14 days'
        AND NOW()-INTERVAL '24 hours 30 minutes'""",channel.lower())
    groups = defaultdict(list)
    for row in rows:
        groups[row["category"]].append(row)
    lines = ["📊 Лента Telegram — последние 14 дней", "Сравнение на отметке 24 часа.",
             "Просмотры и реакции: MTProto или ручной ввод. Источник трафика не определён."]
    for cat, records in sorted(groups.items()):
        valid = [r for r in records if r["views"] is not None]
        med = f"{median(r['views'] for r in valid):.0f}" if valid else "—"
        reach = [r["views"]/r["subscribers"]*100 for r in valid if r["subscribers"]]
        rate = f"{median(reach):.1f}%" if reach else "—"
        rx = [1000*r["reactions"]/r["views"] for r in valid if r["views"] and r["reactions"] is not None]
        fw = [1000*r["forwards"]/r["views"] for r in valid if r["views"] and r["forwards"] is not None]
        fmt = lambda x: f"{median(x):.1f}" if x else "—"
        auto = sum(r.get("mtproto_at") is not None and r.get("manual_at") is None for r in valid)
        manual = sum(r.get("manual_at") is not None for r in valid)
        lines.append(f"{LABELS.get(cat,cat)}: замеры {len(valid)}/{len(records)} (авто {auto}, ручные {manual}), медиана просмотров {med}, "
                     f"просм./подписчики {rate}, реакции/1000 {fmt(rx)}, пересылки/1000 {fmt(fw)}.")
    if not rows:
        lines.append("Пока нет постов, достигших 24 часов.")
    lines.append("Малые выборки не доказывают влияние формата на алгоритм.")
    lines.append("Ручной замер: /tgmetrics ID 1|6|24|48 просмотры реакции пересылки (неизвестное: -).")
    return "\n".join(lines)
