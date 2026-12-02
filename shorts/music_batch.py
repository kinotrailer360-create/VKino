"""Validate a timestamped Lumean soundtrack plan and render a continuous MP3."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

MAX_SECTIONS = 24
MAX_DURATION = 45 * 60
TRANSITION = 1.0


def _seconds(value: str) -> int:
    if not re.fullmatch(r"\d{1,3}:\d{2}(?::\d{2})?", value):
        raise ValueError("Таймкод должен быть MM:SS или HH:MM:SS.")
    parts = [int(x) for x in value.split(":")]
    if any(n >= 60 for n in parts[1:]):
        raise ValueError("Минуты/секунды после двоеточия должны быть меньше 60.")
    result = 0
    for part in parts:
        result = result * 60 + part
    return result


def parse_plan(text: str) -> list[tuple[int, int, str]]:
    result = []
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*([\d:]+)\s*[-–—]\s*([\d:]+)\s*\|\s*(.+?)\s*", line)
        if not match:
            raise ValueError("Каждая строка: 00:00-01:30 | описание музыки.")
        start, end = map(_seconds, match.group(1, 2))
        prompt = match.group(3).strip()
        if start != (result[-1][1] if result else 0):
            raise ValueError("Интервалы должны начинаться с 00:00 и идти без разрывов/наложений.")
        if end - start < 5 or end > MAX_DURATION:
            raise ValueError("Минимум 5 секунд на часть, максимум 45 минут на весь ролик.")
        if not 3 <= len(prompt) <= 1500:
            raise ValueError("Промпт: от 3 до 1500 символов.")
        result.append((start, end, prompt))
        if len(result) > MAX_SECTIONS:
            raise ValueError("Максимум 24 части за один заказ.")
    if not result:
        raise ValueError("Нужна хотя бы одна строка с таймкодом и промптом.")
    return result


async def _run(*cmd: str) -> str:
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate()
    if proc.returncode:
        raise RuntimeError(f"{cmd[0]}: {err.decode(errors='replace')[-250:]}")
    return out.decode()


async def _duration(src: Path) -> float:
    return float((await _run("ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", str(src))).strip())


async def _loop(src: Path, dst: Path) -> None:
    # Loop a period whose first and last samples come from the same point in the source;
    # acrossfade blends the original tail into the beginning instead of a hard restart.
    dur = await _duration(src)
    if dur < 2:
        raise ValueError("Слишком короткий музыкальный исходник.")
    fade = min(1.5, dur / 4)
    chain = (f"[0:a]aresample=48000,aformat=channel_layouts=stereo[x];"
             f"[1:a]aresample=48000,aformat=channel_layouts=stereo[y];"
             f"[x][y]acrossfade=d={fade}:c1=qsin:c2=qsin,"
             f"atrim=start={fade}:end={dur},asetpts=PTS-STARTPTS[a]")
    await _run("ffmpeg", "-v", "error", "-y", "-i", str(src), "-i", str(src),
               "-filter_complex", chain, "-map", "[a]", "-c:a", "pcm_s16le", str(dst))


async def assemble(sections: list[tuple[int, int, str]], tracks: list[Path], work: Path) -> Path:
    if not sections or len(sections) != len(tracks):
        raise ValueError("Не все части готовы.")
    parts = []
    for i, ((start, end, _), source) in enumerate(zip(sections, tracks)):
        loop = work / f"loop_{i}.wav"
        part = work / f"section_{i}.wav"
        await _loop(source, loop)
        length = end - start + (TRANSITION if i < len(sections) - 1 else 0)
        await _run("ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(loop),
                   "-t", str(length), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(part))
        loop.unlink(missing_ok=True)
        parts.append(part)
    out = work / "soundtrack.mp3"
    args = [arg for path in parts for arg in ("-i", str(path))]
    if len(parts) == 1:
        chain = "[0:a]"
    else:
        filters = []
        last = "[0:a]"
        for i in range(1, len(parts)):
            label = f"[mix{i}]"
            filters.append(f"{last}[{i}:a]acrossfade=d={TRANSITION}:c1=qsin:c2=qsin{label}")
            last = label
        chain = ";".join(filters) + ";" + last
    total = sections[-1][1]
    chain += f"atrim=duration={total},afade=t=in:d=0.5,afade=t=out:st={total-1}:d=1[a]"
    await _run("ffmpeg", "-v", "error", "-y", *args, "-filter_complex", chain, "-map", "[a]",
               "-c:a", "libmp3lame", "-b:a", "128k", str(out))
    if abs(await _duration(out) - total) > 0.15:
        raise RuntimeError("Итоговая длительность не совпала с таймкодами.")
    return out
