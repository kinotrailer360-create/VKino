"""Persistent narration library: bounded cache, exact-text corrections and user-approved audio."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path

log = logging.getLogger("shorts")
ROOT = Path(os.getenv("VKINO_DATA", "/tmp/kinomir_data")) / "voice_library"
MIB = 1024 * 1024
CACHE_BYTES = 1024 * MIB
APPROVED_BYTES = 512 * MIB
FREE_RESERVE = 2048 * MIB
EDITOR_MAX = 5000
EDITOR_BYTES = 32 * MIB


def atomic_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def trim_audio(folder: Path, max_files: int, max_bytes: int = CACHE_BYTES,
               reserve: int = FREE_RESERVE) -> None:
    if not folder.exists():
        return
    files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in folder.glob("*.mp3")),
                   key=lambda row: row[0])
    count, total = len(files), sum(row[1] for row in files)
    free = shutil.disk_usage(folder).free
    for _, size, path in files:
        if count <= max_files and total <= max_bytes and free >= reserve:
            break
        path.unlink(missing_ok=True)
        count -= 1
        total -= size
        free = shutil.disk_usage(folder).free


def editor_key(version, lines: list[str]) -> str:
    return hashlib.sha256(json.dumps([version, lines], ensure_ascii=False).encode()).hexdigest()


def editor_cache() -> dict:
    try:
        value = json.loads((ROOT / "editor_cache.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_editor(cache: dict) -> None:
    items = list(cache.items())[-EDITOR_MAX:]
    while items and len(json.dumps(dict(items), ensure_ascii=False).encode()) > EDITOR_BYTES:
        items = items[max(1, len(items)//10):]
    try:
        atomic_json(ROOT / "editor_cache.json", dict(items))
    except OSError as exc:
        log.info("voice editor cache: %s", exc)


def pinned(key: Path) -> Path:
    return ROOT / "approved_phrases" / key.name


def usable(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 1000
    except OSError:
        return False


def _safe_id(value) -> str:
    value = str(value)
    if not re.fullmatch(r"-?\d{1,24}", value):
        raise ValueError("invalid narration id")
    return value


def _size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.exists() else 0


def _link(src: Path, dest: Path) -> None:
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)


def stage(chat: int, revision: str, mp3: Path, work: Path, keys: list[Path], clean: list[str],
          speech: list[str]) -> bool:
    """Save exactly the delivered version until it can be approved. One pending version per chat."""
    base = ROOT / "pending" / _safe_id(chat)
    target = base / _safe_id(revision)
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(ROOT).free < FREE_RESERVE + mp3.stat().st_size:
            return False
        base.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=base, prefix="stage-"))
        try:
            _link(mp3, tmp / "audio.mp3")
            parts = tmp / "phrases"
            parts.mkdir()
            for index, key in enumerate(keys):
                source = work / f"voice_{index}.mp3"
                dest = parts / key.name
                if usable(source) and not dest.exists():
                    _link(source, dest)
            atomic_json(tmp / "text.json", {"clean": clean, "speech": speech,
                                            "revision": str(revision), "keys": [k.name for k in keys]})
            if _size(tmp) > APPROVED_BYTES:
                return False
            if target.exists():
                return False
            tmp.rename(target)
            for old in base.iterdir():
                if old != target and old.is_dir():
                    shutil.rmtree(old, ignore_errors=True)
            return True
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except (OSError, ValueError) as exc:
        log.warning("voice library staging failed: %s", exc)
        return False


def approve(chat: int, revision: str) -> tuple[bool, str]:
    chat_id, rev = _safe_id(chat), _safe_id(revision)
    pending = ROOT / "pending" / chat_id / rev
    archive = ROOT / "approved" / chat_id / rev
    phrases = ROOT / "approved_phrases"
    if (archive / "audio.mp3").is_file() and (archive / "text.json").is_file():
        return True, "Эта озвучка уже сохранена."
    if not usable(pending / "audio.mp3"):
        return False, "Нет локальной копии этой версии. Переозвучь и утверди снова."
    try:
        candidates = [p for p in (pending / "phrases").glob("*.mp3")
                      if usable(p) and not usable(pinned(p))]
        needed = (pending / "audio.mp3").stat().st_size + sum(p.stat().st_size for p in candidates)
        if _size(ROOT / "approved") + _size(phrases) + needed > APPROVED_BYTES:
            return False, "Архив достиг лимита 512 МБ. Старые утверждённые записи не удалены."
        if shutil.disk_usage(ROOT).free < FREE_RESERVE + needed:
            return False, "Недостаточно свободного места для архива. Старые записи сохранены."
        archive.parent.mkdir(parents=True, exist_ok=True)
        phrases.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=archive.parent, prefix="approve-"))
        try:
            _link(pending / "audio.mp3", tmp / "audio.mp3")
            _link(pending / "text.json", tmp / "text.json")
            for src in candidates:
                dst = pinned(src)
                if not dst.exists():
                    _link(src, dst)
            tmp.rename(archive)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(pending, ignore_errors=True)
        return True, f"Сохранено в архиве. Новых утверждённых фрагментов: {len(candidates)}."
    except OSError as exc:
        log.warning("voice library approval failed: %s", exc)
        return False, "Не удалось сохранить архив. MP3 в Telegram остался."


def stats() -> dict:
    return {"approved": sum(1 for _ in (ROOT / "approved").glob("*/*/audio.mp3")),
            "pinned": sum(1 for _ in (ROOT / "approved_phrases").glob("*.mp3")),
            "bytes": _size(ROOT / "approved") + _size(ROOT / "approved_phrases")}
