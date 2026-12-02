
import os
import sys
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts import db_backup


class FakeDateTime:
    @staticmethod
    def now():
        return datetime(2026, 12, 2, 13, 26, 12)

    @staticmethod
    def fromtimestamp(timestamp):
        return datetime.fromtimestamp(timestamp)


@pytest.fixture
def backup_dir(tmp_path, monkeypatch):
    directory = tmp_path / "backups"
    directory.mkdir()

    monkeypatch.setattr(db_backup, "backup_dir", lambda: directory)
    monkeypatch.setattr(db_backup, "ensure_docker", lambda: None)
    monkeypatch.setattr(db_backup, "retention_days", lambda: 14)

    return directory


@pytest.fixture
def valid_dump(tmp_path):
    dump = tmp_path / "backup.dump"
    dump.write_bytes(b"valid PostgreSQL archive content")
    return dump


# ---------------------------------------------------------------------
# Backup filename
# ---------------------------------------------------------------------

def test_backup_name_matches_expected_format():
    assert db_backup.BACKUP_NAME_RE.fullmatch(
        "rsi_2026-12-02_13-26-12.dump"
    )

    assert not db_backup.BACKUP_NAME_RE.fullmatch("backup.dump")
    assert not db_backup.BACKUP_NAME_RE.fullmatch("rsi_backup.dump")
    assert not db_backup.BACKUP_NAME_RE.fullmatch("rsi_2026-12-02.dump")


# ---------------------------------------------------------------------
# Retention configuration
# ---------------------------------------------------------------------

def test_retention_days_defaults_to_14(monkeypatch):
    monkeypatch.delenv("BACKUP_RETENTION_DAYS", raising=False)
    monkeypatch.setattr(db_backup, "PROJECT_ROOT", Path("/nonexistent"))

    assert db_backup.retention_days() == 14


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5"])
def test_retention_days_rejects_invalid_values(monkeypatch, value):
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", value)

    with pytest.raises(ValueError):
        db_backup.retention_days()


def test_retention_days_reads_environment(monkeypatch):
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "30")

    assert db_backup.retention_days() == 30


# ---------------------------------------------------------------------
# CREATE
# ---------------------------------------------------------------------

def test_create_backup_creates_nonempty_archive(backup_dir, monkeypatch):
    validated = []

    def fake_compose(*args, **kwargs):
        command = " ".join(map(str, args))

        if "pg_dump" in command:
            output = kwargs["stdout"]
            assert output is not None
            output.write(b"PostgreSQL custom archive data")

    def fake_validate_archive(path):
        assert path.exists()
        assert path.stat().st_size > 0
        validated.append(path.read_bytes())

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "validate_archive", fake_validate_archive)
    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    result = db_backup.create_backup()

    assert result.exists()
    assert result.is_file()
    assert result.stat().st_size > 0
    assert result.name == "rsi_2026-12-02_13-26-12.dump"
    assert result.read_bytes() == b"PostgreSQL custom archive data"
    assert result.stat().st_mode & 0o777 == 0o600

    assert validated == [b"PostgreSQL custom archive data"]
    assert list(backup_dir.iterdir()) == [result]


def test_create_backup_validates_archive_before_publishing(backup_dir, monkeypatch):
    events = []

    def fake_compose(*args, **kwargs):
        events.append("pg_dump")
        kwargs["stdout"].write(b"archive data")

    def fake_validate(path):
        events.append("validate")
        assert path.exists()
        assert path.stat().st_size > 0

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "validate_archive", fake_validate)
    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    result = db_backup.create_backup()

    assert events == ["pg_dump", "validate"]
    assert result.exists()


def test_create_backup_rejects_empty_dump(backup_dir, monkeypatch):
    def fake_compose(*args, **kwargs):
        # Simulate pg_dump creating an empty file.

        return None

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    with pytest.raises(RuntimeError, match="пустой файл"):
        db_backup.create_backup()

    assert list(backup_dir.iterdir()) == []


def test_create_backup_removes_temporary_file_on_failure(backup_dir, monkeypatch):
    def failing_compose(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "pg_dump")

    monkeypatch.setattr(db_backup, "compose", failing_compose)

    with pytest.raises(subprocess.CalledProcessError):
        db_backup.create_backup()

    assert list(backup_dir.iterdir()) == []


def test_create_backup_does_not_overwrite_existing_archive(backup_dir, monkeypatch):
    existing = backup_dir / "rsi_2026-12-02_13-26-12.dump"
    existing.write_bytes(b"original archive")

    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    with pytest.raises(FileExistsError):
        db_backup.create_backup()

    assert existing.read_bytes() == b"original archive"
    assert list(backup_dir.iterdir()) == [existing]


def test_create_backup_does_not_publish_invalid_archive(backup_dir, monkeypatch):
    def fake_compose(*args, **kwargs):
        kwargs["stdout"].write(b"invalid archive")

    def fake_validate(path):
        raise subprocess.CalledProcessError(1, "pg_restore")

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "validate_archive", fake_validate)
    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    with pytest.raises(subprocess.CalledProcessError):
        db_backup.create_backup()

    # Invalid archive must not become a published backup.
    assert list(backup_dir.iterdir()) == []


# ---------------------------------------------------------------------
# LIST
# ---------------------------------------------------------------------

def test_list_shows_created_backup(backup_dir, monkeypatch, capsys):
    backup = backup_dir / "rsi_2026-12-02_13-26-12.dump"
    backup.write_bytes(b"1234567890")

    monkeypatch.setattr(db_backup, "datetime", FakeDateTime)

    db_backup.list_backups()

    output = capsys.readouterr().out

    assert str(backup) in output
    assert "0.0 MiB" in output
    assert "2026-12-02" in output


def test_list_does_not_show_invalid_filenames(backup_dir, capsys):
    valid = backup_dir / "rsi_2026-12-02_13-26-12.dump"
    invalid = backup_dir / "backup.dump"

    valid.write_bytes(b"valid")
    invalid.write_bytes(b"invalid")

    db_backup.list_backups()

    output = capsys.readouterr().out

    assert valid.name in output
    assert invalid.name not in output


def test_list_reports_empty_directory(backup_dir, capsys):
    db_backup.list_backups()

    output = capsys.readouterr().out

    assert "Резервные копии не найдены" in output


# ---------------------------------------------------------------------
# ARCHIVE VALIDATION
# ---------------------------------------------------------------------

def test_validate_archive_rejects_empty_file(tmp_path):
    dump = tmp_path / "empty.dump"
    dump.touch()

    with pytest.raises(ValueError, match="пустой"):
        db_backup.validate_archive(dump)


def test_validate_archive_rejects_missing_file(tmp_path):
    dump = tmp_path / "missing.dump"

    with pytest.raises(ValueError):
        db_backup.validate_archive(dump)


def test_validate_archive_uses_pg_restore_list(valid_dump, monkeypatch):
    calls = []

    def fake_compose(*args, **kwargs):
        calls.append(args)

        assert args == ("pg_restore", "--list")
        assert kwargs["stdin"].read() == valid_dump.read_bytes()
        assert kwargs["stdout"] == subprocess.DEVNULL

    monkeypatch.setattr(db_backup, "compose", fake_compose)

    db_backup.validate_archive(valid_dump)

    assert calls == [("pg_restore", "--list")]


def test_validate_archive_propagates_invalid_archive_error(valid_dump, monkeypatch):
    def fake_compose(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "pg_restore")

    monkeypatch.setattr(db_backup, "compose", fake_compose)

    with pytest.raises(subprocess.CalledProcessError):
        db_backup.validate_archive(valid_dump)


# ---------------------------------------------------------------------
# RESTORE TEST
# ---------------------------------------------------------------------

def test_restore_rejects_database_without_test_suffix(valid_dump):
    with pytest.raises(ValueError, match="_test"):
        db_backup.restore_test(str(valid_dump), "production")


def test_restore_rejects_production_database(valid_dump, monkeypatch):
    monkeypatch.setattr(
        db_backup,
        "validate_archive",
        lambda path: None,
    )

    monkeypatch.setattr(
        db_backup,
        "compose",
        lambda *args, **kwargs: SimpleNamespace(stdout=b"rsi_test"),
    )

    with pytest.raises(ValueError, match="основную БД"):
        db_backup.restore_test(str(valid_dump), "rsi_test")


def test_restore_validates_archive_before_database_creation(valid_dump, monkeypatch):
    events = []

    def fake_validate(path):
        events.append("validate")

    def fake_compose(*args, **kwargs):
        events.append("compose")
        return SimpleNamespace(stdout=b"rsi_test")

    monkeypatch.setattr(db_backup, "validate_archive", fake_validate)
    monkeypatch.setattr(db_backup, "compose", fake_compose)

    with pytest.raises(ValueError, match="основную БД"):
        db_backup.restore_test(str(valid_dump), "rsi_test")

    assert events == ["validate", "compose"]


def test_restore_creates_database_and_applies_archive(valid_dump, monkeypatch):
    calls = []

    def fake_compose(*args, **kwargs):
        calls.append((args, kwargs))

        command = " ".join(map(str, args))

        if "printf" in command:
            return SimpleNamespace(stdout=b"rsi")

        if "pg_restore" in command:
            assert kwargs["stdin"].read() == valid_dump.read_bytes()

        return SimpleNamespace(stdout=b"")

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "validate_archive", lambda path: None)

    db_backup.restore_test(str(valid_dump), "rsi_restore_test")

    assert len(calls) == 3

    assert "printf" in " ".join(map(str, calls[0][0]))
    assert "createdb" in " ".join(map(str, calls[1][0]))
    assert "pg_restore" in " ".join(map(str, calls[2][0]))

    assert calls[1][0][-1] == "rsi_restore_test"
    assert calls[2][0][-1] == "rsi_restore_test"


def test_restore_keeps_database_after_restore_failure(valid_dump, monkeypatch):
    events = []

    def fake_compose(*args, **kwargs):
        command = " ".join(map(str, args))

        if "printf" in command:
            events.append("get_database")
            return SimpleNamespace(stdout=b"rsi")

        if "createdb" in command:
            events.append("create_database")
            return SimpleNamespace(stdout=b"")

        if "pg_restore" in command:
            events.append("restore")
            raise subprocess.CalledProcessError(1, "pg_restore")

        raise AssertionError(f"Unexpected command: {args}")

    monkeypatch.setattr(db_backup, "compose", fake_compose)
    monkeypatch.setattr(db_backup, "validate_archive", lambda path: None)

    with pytest.raises(RuntimeError, match="оставлена для диагностики"):
        db_backup.restore_test(str(valid_dump), "rsi_restore_test")

    assert events == [
        "get_database",
        "create_database",
        "restore",
    ]


def test_restore_does_not_create_database_when_archive_is_invalid(valid_dump, monkeypatch):
    def fake_validate(path):
        raise subprocess.CalledProcessError(1, "pg_restore")

    def fake_compose(*args, **kwargs):
        pytest.fail("Database must not be created for an invalid archive")

    monkeypatch.setattr(db_backup, "validate_archive", fake_validate)
    monkeypatch.setattr(db_backup, "compose", fake_compose)

    with pytest.raises(subprocess.CalledProcessError):
        db_backup.restore_test(str(valid_dump), "rsi_restore_test")


# ---------------------------------------------------------------------
# CLEANUP
# ---------------------------------------------------------------------

def test_cleanup_removes_only_old_valid_backups(backup_dir):
    old_backup = backup_dir / "rsi_2026-01-01_00-00-00.dump"
    recent_backup = backup_dir / "rsi_2026-12-02_00-00-00.dump"
    unrelated_file = backup_dir / "other.dump"

    for path in (old_backup, recent_backup, unrelated_file):
        path.write_bytes(b"data")

    old_timestamp = (datetime.now() - timedelta(days=20)).timestamp()
    os.utime(old_backup, (old_timestamp, old_timestamp))

    removed = db_backup.cleanup_old(14, backup_dir)

    assert removed == 1
    assert not old_backup.exists()
    assert recent_backup.exists()
    assert unrelated_file.exists()


def test_cleanup_keeps_recent_backups(backup_dir):
    backup = backup_dir / "rsi_2026-12-02_00-00-00.dump"
    backup.write_bytes(b"data")

    removed = db_backup.cleanup_old(14, backup_dir)

    assert removed == 0
    assert backup.exists()


def test_cleanup_does_nothing_when_directory_does_not_exist(tmp_path):
    missing = tmp_path / "missing"

    assert db_backup.cleanup_old(14, missing) == 0
