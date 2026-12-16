"""Озвучка через Lumean (ElevenLabs, Fish Audio, Cartesia): https://lumean.app, документация — api.lumean.app/docs/llm.md.

Ключ — LUMEAN_API_KEY. Сервис и голос — из настроек бота (свой клон голоса, команда /clone), иначе
LUMEAN_SERVICE / LUMEAN_VOICE_ID, иначе ElevenLabs и первый мужской русский голос его библиотеки.
Шаблон под сервис и голос бот находит по имени или создаёт сам и дальше переиспользует.

Озвучка в Lumean асинхронная: заказ → ждём статус → скачиваем mp3. Чтобы не платить минимум за каждую
фразу, весь ролик идёт одним заказом, фразы разделены бесплатными паузами {{pause=…}}, а потом
дорожка режется по этим паузам.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from . import budget, usage
from .ai import _env_key

API = os.getenv("LUMEAN_API_URL", "https://api.lumean.app/api/public").rstrip("/")
KEY = _env_key("LUMEAN_API_KEY")  # находит и имя, набранное с русскими буквами-двойниками
SERVICE = os.getenv("LUMEAN_SERVICE", "elevenlabs").strip() or "elevenlabs"  # elevenlabs | fishaudio | cartesia
VOICE_ID = os.getenv("LUMEAN_VOICE_ID", "").strip()
MODEL = os.getenv("LUMEAN_MODEL", "eleven_multilingual_v2").strip()
SPEED = float(os.getenv("LUMEAN_SPEED", "1.15"))  # 0.7..1.2 (ElevenLabs)
# живость голоса: ниже stability — больше интонаций и эмоций (0.5 звучало ровно, «эмоций мало»); style —
# насколько ярко передаётся манера голоса
STABILITY = float(os.getenv("LUMEAN_STABILITY", "0.35"))
STYLE = float(os.getenv("LUMEAN_STYLE", "0.18"))
TEMPLATE_NAME = "KinoMir360 TTS"
CLONE_SERVICES = ("fishaudio", "cartesia")
PAUSE = 1.0  # сек тишины между фразами — по ним режем дорожку
WAIT = 240  # сек на готовность заказа
DONE = {"completed", "result_delivered"}
FAILED = {"failed", "compensated", "cancelled"}

log = logging.getLogger("shorts")
_templates: dict[tuple[str, str, str], str] = {}  # сервис, полный голос, имя с отпечатком -> id шаблона
_library: dict[str, list[dict[str, Any]]] = {}  # пол -> голоса библиотеки
_restored_config: dict[str, Any] = {}
voice_name = ""  # какой голос выбран — для подписи в /voice


class LumeanError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(KEY)


def use_voice(service: str | None, voice_id: str | None, config: dict[str, Any] | None = None) -> None:
    """Голос из настроек бота (например, свой клон) — поверх переменных окружения."""
    global SERVICE, VOICE_ID, _restored_config
    SERVICE = service or os.getenv("LUMEAN_SERVICE", "elevenlabs").strip() or "elevenlabs"
    VOICE_ID = voice_id or os.getenv("LUMEAN_VOICE_ID", "").strip()
    settings = (config or {}).get("tts_settings")
    _restored_config = (config or {}) if (service == "elevenlabs" and voice_id
                                            and isinstance(settings, dict)
                                            and settings.get("voice_id") == voice_id) else {}


def restored_config_key() -> str:
    if not _restored_config:
        return ""
    return hashlib.sha256(json.dumps(_restored_config, sort_keys=True).encode()).hexdigest()


async def _call(session: aiohttp.ClientSession, method: str, path: str, **kw: Any) -> Any:
    async with session.request(method, f"{API}{path}", headers={"X-API-KEY": KEY, "Accept": "application/json"},
                               **kw) as resp:
        try:
            body = await resp.json(content_type=None)
        except Exception:  # noqa: BLE001
            body = {"message": (await resp.text())[:200]}
    if resp.status >= 400 or (isinstance(body, dict) and body.get("success") is False):
        msg = body.get("message") if isinstance(body, dict) else body
        reason = body.get("reason") or body.get("error_code") if isinstance(body, dict) else None
        if resp.status == 402:
            msg = f"не хватает средств на балансе Lumean ({msg})"
        if isinstance(body, dict) and isinstance(body.get("errors"), dict):  # 422: что именно не так
            msg = f"{msg} — " + "; ".join(f"{k}: {' '.join(map(str, v)) if isinstance(v, list) else v}"
                                          for k, v in body["errors"].items())
        raise LumeanError(f"Lumean HTTP {resp.status}{f' {reason}' if reason else ''}: {str(msg)[:200]}")
    return body.get("data") if isinstance(body, dict) and "data" in body else body


async def elevenlabs_config_from_order(order_id: str) -> dict[str, Any]:
    """Read the ElevenLabs configuration snapshot of a completed order."""
    try:
        url = urlsplit(order_id)
        if url.scheme == "https" and url.netloc in ("lumean.app", "www.lumean.app"):
            path = re.fullmatch(r"/orders/([^/]+)/?", url.path)
            if path:
                order_id = path[1]
        order_id = str(UUID(order_id))
    except ValueError as exc:
        raise LumeanError("Нужен ID старого заказа в Lumean (UUID).") from exc
    if not enabled():
        raise LumeanError("Ключ Lumean не подключён.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        order = await _call(session, "GET", f"/orders/{order_id}")
    if not isinstance(order, dict) or order.get("status") not in DONE:
        raise LumeanError("Нужен завершённый заказ с удачной озвучкой.")
    template = order.get("template")
    if not isinstance(template, dict) or template.get("service_key") != "elevenlabs":
        raise LumeanError("В этом заказе не найден шаблон ElevenLabs.")
    config = template.get("config")
    settings = config.get("tts_settings") if isinstance(config, dict) else None
    voice = settings.get("voice_id") if isinstance(settings, dict) else None
    if not isinstance(voice, str) or not voice.strip():
        raise LumeanError("В настройках заказа не найден ID голоса.")
    return config


async def _pick_voice(session: aiohttp.ClientSession) -> str:
    """Мужской голос с русским из библиотеки ElevenLabs (если LUMEAN_VOICE_ID не задан)."""
    global voice_name
    if VOICE_ID:
        return VOICE_ID
    data = await _call(session, "GET", "/voices/elevenlabs/library",
                       params={"required_languages": "ru", "gender": "male", "page": 0, "page_size": 30})
    voices = [v for v in (data or {}).get("voices") or [] if isinstance(v, dict) and v.get("voice_id")]
    if not voices:
        raise LumeanError("в библиотеке ElevenLabs не нашлось мужского русского голоса — задайте LUMEAN_VOICE_ID")
    ru = [v for v in voices if str(v.get("language") or "").lower().startswith("ru")]
    best = (ru or voices)[0]
    voice_name = str(best.get("name") or "")
    log.info("shorts: Lumean voice %s (%s)", best["voice_id"], voice_name)
    return str(best["voice_id"])


async def library(gender: str) -> list[dict[str, Any]]:
    """Русские голоса библиотеки ElevenLabs для выбора кнопками: [{voice_id, name, preview_url, …}]."""
    if gender not in _library:
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            data = await _call(session, "GET", "/voices/elevenlabs/library",
                               params={"required_languages": "ru", "gender": gender, "page": 0, "page_size": 30})
        voices = [v for v in (data or {}).get("voices") or [] if isinstance(v, dict) and v.get("voice_id")]
        voices.sort(key=lambda v: not str(v.get("language") or "").lower().startswith("ru"))
        _library[gender] = voices[:12]
    return _library[gender]


async def preview(url: str) -> bytes:
    """Демо-запись голоса из библиотеки (бесплатно, без заказа)."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session, session.get(url) as resp:
        resp.raise_for_status()
        return await resp.read()


def _config(service: str, voice: str, *, include_restored: bool = True) -> dict[str, Any]:
    if include_restored and service == "elevenlabs" and voice == VOICE_ID and _restored_config:
        return _restored_config
    if service == "cartesia":
        speed = min(max(SPEED, 0.6), 1.5)
        return {"tts_settings": {"voice_id": voice, "model_id": "sonic-3", "language_code": "ru",
                                 "voice_settings": {"speed": speed}}}
    if service == "fishaudio":
        return {"tts_settings": {"voice_id": voice}}  # язык Fish определяет сам
    stability = min(max(STABILITY, 0.0), 1.0)
    v3_family = MODEL in {"eleven_v3", "eleven_v3_beta"}
    return {"tts_settings": {
        "mode": "mode_v1", "model_id": MODEL, "voice_id": voice, "language_code": "ru",
        "advanced_voice_settings": True,
        "prev_next_text": not v3_family,
        "voice_settings": {"stability": round(stability * 2) / 2 if v3_family else stability, "similarity_boost": 0.75,
                           "style": min(max(STYLE, 0.0), 1.0), "use_speaker_boost": True,
                           "speed": min(max(SPEED, 0.7), 1.2)},
        "output_settings": {"audio_format": "mp3"},
    }}


def _option_value(option: Any) -> str:
    return str(option.get("value") or option.get("id") or "") if isinstance(option, dict) else str(option or "")


async def _default_model(session: aiohttp.ClientSession, service: str) -> str:
    """Модель сервиса из GET /templates/config-options: значение по умолчанию, иначе первая из списка."""
    data = await _call(session, "GET", "/templates/config-options", params={"service": service})
    field = ((data or {}).get("tts_settings") or {}).get("model_id") if isinstance(data, dict) else None
    options = (field.get("options") or []) if isinstance(field, dict) else []
    if isinstance(options, dict):  # {"значение": "название"}
        options = list(options)
    model = (_option_value(field.get("default")) if isinstance(field, dict) else "") or \
        next((v for v in map(_option_value, options) if v), "")
    if not model:
        raise LumeanError(f"не нашёл модель {service} в config-options: {str(data)[:200]}")
    return model


async def _template_id(session: aiohttp.ClientSession, service: str | None = None, voice: str | None = None) -> str:
    """Шаблон под сервис и голос (по умолчанию — текущие): найти по имени или создать один раз."""
    explicit = bool(voice)
    service = service or SERVICE
    voice = voice or (VOICE_ID if (VOICE_ID or service != "elevenlabs") else await _pick_voice(session))
    if not voice:
        raise LumeanError(f"для сервиса {service} не задан голос (LUMEAN_VOICE_ID или /clone)")
    default = service == "elevenlabs" and not VOICE_ID and not explicit
    name = TEMPLATE_NAME if default else f"{TEMPLATE_NAME} {service} {voice[:8]}"
    config = _config(service, voice)
    if service == "elevenlabs":
        signature = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]
        name = f"{name} {signature}"
    cache_key = (service, voice, name)
    if cache_key in _templates:
        return _templates[cache_key]
    data = await _call(session, "GET", "/templates", params={"page": 1, "search": name, "service": service})
    for t in (data or {}).get("items") or []:
        if t.get("name") == name and t.get("id"):
            _templates[cache_key] = str(t["id"])
            return _templates[cache_key]
    if service == "fishaudio":  # модели Fish в Lumean меняются — берём ту, что предлагает сам сервис
        config["tts_settings"]["model_id"] = await _default_model(session, service)
    created = await _call(session, "POST", "/templates",
                          json={"service_key": service, "name": name, "config": config})
    _templates[cache_key] = str(created["id"])
    log.info("shorts: Lumean template %s (%s) created", created["id"], name)
    return _templates[cache_key]


async def create_clone(audio: bytes, name: str, service: str = "fishaudio") -> dict[str, Any]:
    """Отправить образец голоса на клонирование; возвращает клон (status pending/cloning/…)."""
    import base64

    if service not in CLONE_SERVICES:
        raise LumeanError(f"клонирование есть только у {', '.join(CLONE_SERVICES)}")
    audio = await _to_wav(audio)  # голосовые Telegram — OGG/Opus, а OGG и MP3 Lumean не опознаёт
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        return await _call(session, "POST", f"/voices/{service}/clones", json={
            "display_name": name[:128], "reference_audio": "data:audio/wav;base64," + base64.b64encode(audio).decode(),
            "language": "ru", "consent_confirmed": True})


async def _to_wav(audio: bytes) -> bytes:
    """Образец голоса → WAV моно 44.1 кГц, до 2 минут (по WAV Lumean точно узнаёт формат)."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "voice.in", Path(tmp) / "voice.wav"
        src.write_bytes(audio)
        await _run("ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-t", "120", "-ac", "1", "-ar", "44100",
                   "-c:a", "pcm_s16le", str(dst))
        return dst.read_bytes()


async def ready_clones(service: str = "fishaudio") -> list[dict[str, Any]]:
    """Готовые клоны голоса в аккаунте Lumean, новые первыми (чтобы не записывать голос заново)."""
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        data = await _call(session, "GET", f"/voices/{service}/clones", params={"status": "ready", "per_page": 20})
    return [c for c in (data or {}).get("items") or [] if c.get("voice_id")]


async def clone_status(clone_id: str, service: str = "fishaudio") -> dict[str, Any]:
    """Найти свой клон по id: status (pending/cloning/ready/failed), voice_id, error."""
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        data = await _call(session, "GET", f"/voices/{service}/clones", params={"per_page": 100})
    for c in (data or {}).get("items") or []:
        if str(c.get("id")) == clone_id:
            return c
    raise LumeanError("клон не найден")


async def _wait_files(session: aiohttp.ClientSession, order: dict[str, Any], wait: float = WAIT) -> list[str]:
    """Дождаться готовности заказа; пути файлов результата."""
    oid = order["id"]
    status, waited = order.get("status"), 0.0
    while status not in DONE:
        if status in FAILED or status == "partially_completed":
            reason = (order.get("result") or {}).get("user_message") or status
            raise LumeanError(f"заказ не выполнен: {reason}")
        if waited >= wait:
            raise LumeanError(f"заказ не готов за {wait:.0f} с (статус {status})")
        await asyncio.sleep(3)
        waited += 3
        order = await _call(session, "GET", f"/orders/{oid}")
        status = order.get("status")
    files = (order.get("result") or {}).get("files") or []
    if not files:
        raise LumeanError("заказ готов, но файла нет")
    return [str(f) for f in files]


async def _download(session: aiohttp.ClientSession, path: str, out: Path) -> Path:
    link = await _call(session, "POST", "/storage/url", json={"path": path})
    async with session.get(link["url"]) as resp:
        resp.raise_for_status()
        out.write_bytes(await resp.read())
    return out


async def _order_audio(session: aiohttp.ClientSession, text: str, out: Path, wait: float = WAIT,
                       service: str | None = None, voice: str | None = None) -> Path:
    # учёт расходов: озвучка оплачивается по символам (паузы {{pause=…}} — не текст)
    chars = len(re.sub(r"\{\{[^}]*\}\}", "", text).strip())
    usage.record("tts_chars", chars)
    usage.record("tts_orders")
    # свой кошелёк «озвучка»: лимит проверяется ДО заказа; цена за 1000 символов — из .env
    async with budget.guard("tts", "tts", chars / 1000 * budget.price("lumean_tts_per_1k"), "lumean-tts") as r:
        order = await _call(session, "POST", "/orders", json={
            "template_id": await _template_id(session, service, voice), "input_text": text,
            "name": "KinoMir360 short"})
        await r.settle(None, {"chars": chars, "order": str((order or {}).get("id") if isinstance(order, dict) else "")})
    return await _download(session, (await _wait_files(session, order, wait))[0], out)


CONTEXT_QUOTE_TTL = 900


def context_profile() -> str:
    """Fingerprint the selected voice and its complete active settings without changing either."""
    if SERVICE != "elevenlabs" or not VOICE_ID:
        raise LumeanError("выберите голос ElevenLabs")
    config = _config(SERVICE, VOICE_ID)
    if config["tts_settings"].get("model_id") not in {"eleven_v4", "eleven_multilingual_v2"}:
        raise LumeanError("соседний текст доступен в VKino для ElevenLabs V2 и V4")
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def context_payload(template_id: str, text: str) -> dict[str, Any]:
    return {"template_id": template_id, "input_text": text, "config_override": {
        "tts_settings": {"prev_next_text": True, "request_ids": False},
    }}


async def _context_price(session: aiohttp.ClientSession, payload: dict[str, Any]) -> dict[str, int]:
    data = await _call(session, "POST", "/orders/chunks/preview", json=payload)
    for _ in range(10):
        if not isinstance(data, dict) or data.get("status") != "processing":
            break
        preview_id = str(data.get("preview_id") or "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", preview_id):
            raise LumeanError("Lumean не вернул идентификатор расчёта")
        await asyncio.sleep(2)
        data = await _call(session, "GET", f"/orders/chunks/preview/{preview_id}")
    total = data.get("summary") if isinstance(data, dict) and data.get("status") == "ready" else None
    if not isinstance(total, dict):
        raise LumeanError("цена Lumean недоступна, заказ не создан")
    if total.get("caps_ok") is not True or total.get("has_blocked_content") or total.get("blocked_chunks"):
        raise LumeanError("Lumean не принял разбивку или часть текста, заказ не создан")
    keys = ("total_price_units", "total_effective_length", "chunks_count")
    if any(type(total.get(k)) is not int or total[k] < (0 if k == "total_price_units" else 1) for k in keys):
        raise LumeanError("Lumean не вернул полную цену, заказ не создан")
    price = {k: total[k] for k in keys}
    display = total.get("cost_display") or {}
    if isinstance(display, dict) and display.get("display_currency") == "rub":
        rub = (display.get("amounts") or {}).get("rub", {})
        if isinstance(rub, dict) and type(rub.get("amount")) is int and rub["amount"] >= 0:
            price["rub_minor"] = rub["amount"]
    return price


async def quote_context(text: str) -> dict[str, Any]:
    """Free preview of the same single chapter request that will be made after approval."""
    profile = context_profile()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        template = await _template_id(session, "elevenlabs", VOICE_ID)
        if profile != context_profile():
            raise LumeanError("настройки голоса изменились, рассчитайте цену ещё раз")
        price = await _context_price(session, context_payload(template, text))
    return {"template": template, "profile": profile, "text": text, "price": price}


async def synthesize_context(quote: dict[str, Any], out: Path, reference: str) -> Path:
    """Run exactly one approved order. Never retry a paid POST automatically."""
    if quote["profile"] != context_profile():
        raise LumeanError("настройки голоса изменились, рассчитайте цену ещё раз")
    payload = context_payload(quote["template"], quote["text"])
    wait = WAIT + len(quote["text"]) / 5
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=wait + 60)) as session:
        current = await _context_price(session, payload)
        if current != quote["price"] or quote["profile"] != context_profile():
            raise LumeanError("разбивка, цена или настройки изменились, заказ не создан")
        chars = current["total_effective_length"]
        async with budget.guard("tts", "tts", chars / 1000 * budget.price("lumean_tts_per_1k"),
                                "lumean-tts") as reservation:
            order = await _call(session, "POST", "/orders", json={**payload, "name": reference})
            await reservation.settle(None, {"chars": chars, "order": str(order["id"])})
        usage.record("tts_chars", chars)
        usage.record("tts_orders")
        return await _download(session, (await _wait_files(session, order, wait))[0], out)


async def make_music(prompt: str, out_dir: Path, name: str, variants: int = 2, wait: float = 420, *,
                     duration_seconds: int = 30) -> list[Path]:
    """Инструментальные треки по описанию, 10–30 секунд; цена за вариант."""
    if not isinstance(duration_seconds, int) or not 10 <= duration_seconds <= 30:
        raise ValueError("Lumean music duration must be 10–30 seconds")
    if not 1 <= variants <= 4:
        raise ValueError("Lumean music variants must be 1–4")
    out_dir.mkdir(parents=True, exist_ok=True)
    usage.record("music_tracks", variants)
    timeout = aiohttp.ClientTimeout(total=wait + 120)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with budget.guard("ai", "music", variants * budget.price("lumean_music_track"), "lumean-music") as r:
            order = await _call(session, "POST", "/orders", json={
                "task_type": "music", "name": f"KinoMir360 {name}",
                "task_data": {"prompt": prompt, "n_variants": variants, "force_instrumental": True,
                              "music_length_ms": duration_seconds * 1000}})
            await r.settle(None, {"tracks": variants})
        files = await _wait_files(session, order, wait)
        return [await _download(session, f, out_dir / f"{name}_{i}.mp3") for i, f in enumerate(files)]


async def _run(*cmd: str) -> str:
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate()
    if proc.returncode:
        raise LumeanError(f"{cmd[0]}: {err.decode(errors='ignore')[-200:]}")
    return out.decode(errors="ignore") + err.decode(errors="ignore")


def _pick_cuts(silences: list[tuple[float, float]], weights: list[float], total: float,
               pause: float) -> list[tuple[float, float]]:
    """Какие паузы — наши границы фраз. Не просто самые длинные: у ElevenLabs пауза на тире или точке внутри
    фразы («Пятый — «Мстители: Финал». Здесь…») бывает не короче нашей, и тогда весь звук съезжает на фразу.
    Ищем набор пауз, при котором длина каждого куска ближе всего к ожидаемой по длине текста фразы, а пауза
    короче нашей {{pause}} — штраф."""
    n, m = len(weights), len(silences)
    rate = max(total - (n - 1) * pause, total * 0.5) / max(sum(weights), 1.0)
    want = [w * rate + pause for w in weights]  # от середины паузы до середины следующей
    mids = [(s + e) / 2 for s, e in silences]

    def penalty(j: int) -> float:
        dur = silences[j][1] - silences[j][0]
        return 6 * max(0.0, pause * 0.9 - dur)

    inf = float("inf")
    cost = [[inf] * m for _ in range(n - 1)]
    back = [[-1] * m for _ in range(n - 1)]
    for j in range(m):
        cost[0][j] = abs(mids[j] - (want[0] - pause / 2)) + penalty(j)
    for k in range(1, n - 1):
        for j in range(k, m):
            best, arg = inf, -1
            for i in range(k - 1, j):
                c = cost[k - 1][i]
                if c < inf:
                    c += abs(mids[j] - mids[i] - want[k])
                    if c < best:
                        best, arg = c, i
            if arg >= 0:
                cost[k][j], back[k][j] = best + penalty(j), arg
    last = n - 2
    end = min(range(last, m), key=lambda j: cost[last][j] + abs(total - mids[j] - (want[-1] - pause / 2)))
    picked = [end]
    for k in range(last, 0, -1):
        picked.append(back[k][picked[-1]])
    return [silences[j] for j in reversed(picked)]


async def _speech_spans(path: Path, parts: int, pause: float = PAUSE,
                        weights: list[float] | None = None) -> list[tuple[float, float]]:
    """Отрезки речи: режем по parts-1 паузам (наши {{pause}} между фразами), сверяясь с длиной фраз."""
    log_text = await _run("ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
                          "-af", f"silencedetect=noise=-38dB:d={min(pause * 0.6, 0.25):.2f}", "-f", "null", "-")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log_text)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log_text)]
    total = float((await _run("ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(path))).strip().splitlines()[0])
    silences = [(s, e) for s, e in zip(starts, ends) if 0.05 < s and e < total - 0.05]  # не края дорожки
    if len(silences) < parts - 1:
        raise LumeanError(f"не удалось разрезать озвучку на фразы ({len(silences)} пауз из {parts - 1})")
    if weights and len(weights) == parts:
        cuts = _pick_cuts(silences, weights, total, pause)
    else:
        cuts = sorted(sorted(silences, key=lambda se: se[1] - se[0], reverse=True)[:parts - 1])
    bounds = [0.0] + [x for s, e in cuts for x in (s, e)] + [total]
    return [(bounds[2 * i], bounds[2 * i + 1]) for i in range(parts)]


async def synthesize(lines: list[str], parts: list[Path], work: Path, pause: float = PAUSE,
                     service: str | None = None, voice: str | None = None) -> None:
    """Озвучить все фразы одним заказом и разложить по файлам parts (mp3, по фразе на файл).

    pause — тишина между фразами; у длинных фраз (обзор) свои паузы в речи длиннее — нужна и наша длиннее.
    """
    text = f"\n{{{{pause={pause:g}}}}}\n".join(lines)
    full = work / f"lumean_full_{(voice or 'default')[:8]}.mp3"
    wait = WAIT + len(text) / 5  # длинный текст Lumean озвучивает дольше
    timeout = aiohttp.ClientTimeout(total=wait + 60)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        await _order_audio(session, text, full, wait, service, voice)
    spans = [(0.0, 0.0)] if len(lines) == 1 else await _speech_spans(
        full, len(lines), pause, [float(len(re.sub(r"\{\{.*?\}\}|[^\w]", "", ln)) or 1) for ln in lines])
    for (start, end), part in zip(spans, parts):
        cut = ["-ss", f"{start:.3f}", "-to", f"{end:.3f}"] if end > start else []
        await _run("ffmpeg", "-v", "error", "-y", "-i", str(full), *cut,
                   "-c:a", "libmp3lame", "-q:a", "3", str(part))
    full.unlink(missing_ok=True)
