"""Owner-requested export of an approved narration to a fixed private Drive folder."""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import stat
from pathlib import Path

from . import process, voice_library

DESTINATION = "km360drive:KinoMir360/01_VOICE_INBOX"
CONFIG = Path(os.getenv("VKINO_DATA", "/data")) / "rclone" / "rclone.conf"


async def export_approved(chat_id: int, revision: str) -> tuple[bool, str]:
    """Never regenerate TTS, export pending audio, or accept a caller-defined path."""
    chat, rev = str(chat_id), str(revision)
    if not re.fullmatch(r"-?\d{1,24}", chat) or not re.fullmatch(r"\d{1,24}", rev):
        return False, "Некорректная версия озвучки."
    source = voice_library.ROOT / "approved" / chat / rev / "audio.mp3"
    if not voice_library.usable(source):
        return False, "Сначала утверди эту озвучку."
    binary = shutil.which("rclone")
    try:
        configured = CONFIG.is_file() and not (stat.S_IMODE(CONFIG.stat().st_mode) & 0o077)
    except OSError:
        configured = False
    if not binary or not configured:
        return False, "Google Диск ещё не подключён на сервере. MP3 сохранён в архиве."
    filename = f"voice_{rev}.mp3"
    try:
        code, _, _ = await process.communicate(
            binary, "copyto", str(source), f"{DESTINATION}/{filename}",
            "--config", str(CONFIG), "--immutable", "--contimeout", "10s",
            "--timeout", "30s", "--retries", "2", "--low-level-retries", "2",
            "--stats", "0", "--log-level", "ERROR", timeout=120,
        )
    except (OSError, asyncio.TimeoutError):
        return False, "Не удалось связаться с Google Диском. MP3 сохранён, повтори позже."
    if code:
        return False, "Google Диск не подтвердил выгрузку. Проверь подключение или повтори позже."
    return True, filename
