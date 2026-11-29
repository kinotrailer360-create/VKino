import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

from shorts import drive_export, voice_library


def setup_export(tmp_path, monkeypatch):
    root = tmp_path / "voice_library"
    config = tmp_path / "rclone.conf"
    config.write_text("[km360drive]\n")
    config.chmod(0o600)
    monkeypatch.setattr(voice_library, "ROOT", root)
    monkeypatch.setattr(drive_export, "CONFIG", config)
    monkeypatch.setattr(drive_export.shutil, "which", lambda _: "/usr/bin/rclone")
    run = AsyncMock(return_value=(0, b"", b""))
    monkeypatch.setattr(drive_export.process, "communicate", run)
    return root, config, run


def test_pending_and_unsafe_versions_never_export(tmp_path, monkeypatch):
    root, _, run = setup_export(tmp_path, monkeypatch)
    pending = root / "pending" / "123" / "456" / "audio.mp3"
    pending.parent.mkdir(parents=True)
    pending.write_bytes(b"a" * 2048)
    for chat, rev in [(123, "456"), (123, "../456"), ("../123", "456")]:
        assert not asyncio.run(drive_export.export_approved(chat, rev))[0]
    run.assert_not_called()


def test_approved_fixed_destination_and_retry(tmp_path, monkeypatch):
    root, config, run = setup_export(tmp_path, monkeypatch)
    audio = root / "approved" / "123" / "456" / "audio.mp3"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"a" * 2048)
    for _ in range(2):
        assert asyncio.run(drive_export.export_approved(123, "456")) == (True, "voice_456.mp3")
    args = run.call_args.args
    assert args[:4] == ("/usr/bin/rclone", "copyto", str(audio),
                       "km360drive:KinoMir360/01_VOICE_INBOX/voice_456.mp3")
    assert "--immutable" in args
    assert str(config) in args
    assert audio.exists()


def test_missing_credentials_and_failure_keep_original(tmp_path, monkeypatch):
    root, config, run = setup_export(tmp_path, monkeypatch)
    audio = root / "approved" / "123" / "456" / "audio.mp3"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"a" * 2048)
    config.chmod(0o644)
    assert not asyncio.run(drive_export.export_approved(123, "456"))[0]
    run.assert_not_called()
    config.chmod(0o600)
    run.return_value = (1, b"", b"secret-token")
    ok, note = asyncio.run(drive_export.export_approved(123, "456"))
    assert not ok and "secret-token" not in note
    assert audio.exists()
