
from __future__ import annotations

import argparse
import logging
import os
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKUP_NAME_RE = re.compile(r"^rsi_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.dump$")
LOG = logging.getLogger("db_backup")


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )


def backup_dir() -> Path:
    value = os.environ.get("BACKUP_DIR")
    path = Path(value).expanduser() if value else PROJECT_ROOT / "backups"
    return path.resolve()


def retention_days() -> int:
    value = os.environ.get("BACKUP_RETENTION_DAYS")
    if value is None:
        env_file = PROJECT_ROOT / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                match = re.match(r"^\s*BACKUP_RETENTION_DAYS\s*=\s*(.*?)\s*$", line)
                if match:
                    value = match.group(1).split("#", 1)[0].strip().strip("\"'")
                    break
    if value in (None, ""):
        value = "14"
    try:
        days = int(value)
    except ValueError as exc:
        raise ValueError("BACKUP_RETENTION_DAYS должен быть положительным целым числом") from exc
    if days <= 0:
        raise ValueError("BACKUP_RETENTION_DAYS должен быть положительным целым числом")
    return days


def compose(*args: str, stdin=None, stdout=None, capture_output: bool = False) -> subprocess.CompletedProcess:
    command = [
        "docker", "compose", "--project-directory", str(PROJECT_ROOT),
        "exec", "-T", "db", *args,
    ]
    return subprocess.run(
        command,
        stdin=stdin,
        stdout=subprocess.PIPE if capture_output and stdout is None else stdout,
        stderr=subprocess.PIPE if capture_output else None,
        text=False,
        check=True,
    )


def ensure_docker() -> None:
    if not shutil_which("docker"):
        raise RuntimeError("docker не найден в PATH")


def shutil_which(command: str) -> str | None:
    # Avoid importing a larger dependency; this is equivalent to shutil.which.
    from shutil import which
    return which(command)


def validate_archive(path: Path) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"файл дампа не существует или пустой: {path}")
    with path.open("rb") as dump:
        compose("pg_restore", "--list", stdin=dump, stdout=subprocess.DEVNULL)


def cleanup_old(days: int, directory: Path | None = None) -> int:
    directory = directory or backup_dir()
    if not directory.exists():
        return 0
    cutoff = datetime.now().timestamp() - days * 86400
    removed = 0
    for path in directory.iterdir():
        if not path.is_file() or not BACKUP_NAME_RE.fullmatch(path.name):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                LOG.info("Удаляется старая копия: %s", path)
                path.unlink()
                removed += 1
        except OSError:
            LOG.exception("Не удалось удалить старую копию: %s", path)
            raise
    return removed


def create_backup() -> Path:
    ensure_docker()
    directory = backup_dir()
    directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir() or not os.access(directory, os.W_OK):
        raise RuntimeError(f"директория резервных копий недоступна для записи: {directory}")

    days = retention_days()
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    final_path = directory / f"rsi_{timestamp}.dump"
    if final_path.exists():
        raise FileExistsError(f"резервная копия уже существует: {final_path}")

    fd, temp_name = tempfile.mkstemp(prefix=f".rsi_{timestamp}.", suffix=".tmp", dir=directory)
    temp_path = Path(temp_name)
    try:
        os.fchmod(fd, 0o600)
        LOG.info("Начато резервное копирование PostgreSQL")
        LOG.info("Файл: %s", final_path)
        with os.fdopen(fd, "wb") as dump:
            compose(
                "sh", "-c",
                'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc',
                stdout=dump,
            )
            dump.flush()
            os.fsync(dump.fileno())

        if temp_path.stat().st_size == 0:
            raise RuntimeError("pg_dump создал пустой файл")
        validate_archive(temp_path)

        # Atomic publication; os.link refuses to overwrite an existing target.
        os.link(temp_path, final_path)
        temp_path.unlink()
        LOG.info("Резервная копия успешно создана")

        cleanup_old(days, directory)
        LOG.info("Ротация завершена (срок хранения: %s дн.)", days)
        return final_path
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            LOG.exception("Не удалось удалить временный файл: %s", temp_path)


def list_backups() -> None:
    directory = backup_dir()
    files = sorted(
        (p for p in directory.glob("rsi_*.dump") if p.is_file() and BACKUP_NAME_RE.fullmatch(p.name)),
        key=lambda p: p.name,
        reverse=True,
    ) if directory.exists() else []
    if not files:
        print(f"Резервные копии не найдены: {directory}")
        return
    for path in files:
        size_mb = path.stat().st_size / (1024 * 1024)
        modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        print(f"{path}  |  {size_mb:.1f} MiB  |  {modified}")


def restore_test(dump_argument: str, target_db: str) -> None:
    ensure_docker()
    dump_path = Path(dump_argument).expanduser().resolve()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", target_db):
        raise ValueError("имя целевой БД должно соответствовать шаблону *_test")
    validate_archive(dump_path)

    result = compose(
        "sh", "-c", 'printf "%s" "$POSTGRES_DB"',
        capture_output=True,
    )
    production_db = result.stdout.decode().strip()
    if target_db == production_db:
        raise ValueError("восстановление в основную БД запрещено")

    LOG.info("Будет создана новая БД '%s'. Существующие БД не удаляются.", target_db)
    # createdb fails if the target already exists; we never drop or overwrite it.
    compose(
        "sh", "-c", 'exec createdb -U "$POSTGRES_USER" "$1"',
        "sh", target_db,
    )

    try:
        with dump_path.open("rb") as dump:
            # pg_restore reads stdin when no archive filename is supplied.
            compose(
                "sh", "-c",
                'exec pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$1"',
                "sh", target_db,
                stdin=dump,
            )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"восстановление не завершилось. БД '{target_db}' оставлена для диагностики; "
            "удалите её вручную после проверки."
        ) from exc

    LOG.info("Восстановление завершено в '%s'. Проверьте таблицы и данные перед использованием.", target_db)


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Резервное копирование PostgreSQL в Docker Compose")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("create", help="создать и проверить резервную копию")
    subparsers.add_parser("list", help="показать резервные копии")
    subparsers.add_parser("cleanup", help="удалить копии старше BACKUP_RETENTION_DAYS")
    restore_parser = subparsers.add_parser("restore-test", help="восстановить дамп в новую БД *_test")
    restore_parser.add_argument("dump", help="путь к .dump")
    restore_parser.add_argument("database", help="имя новой тестовой БД, оканчивающееся на _test")

    args = parser.parse_args()
    try:
        if args.command == "create":
            create_backup()
        elif args.command == "list":
            list_backups()
        elif args.command == "cleanup":
            count = cleanup_old(retention_days())
            LOG.info("Удалено старых резервных копий: %s", count)
        elif args.command == "restore-test":
            restore_test(args.dump, args.database)
        return 0
    except subprocess.CalledProcessError as exc:
        LOG.error("Команда завершилась с ошибкой (код %s): %s", exc.returncode, exc.cmd)
        if exc.stderr:
            LOG.error("%s", exc.stderr.decode(errors="replace").strip())
    except Exception as exc:
        LOG.error("%s", exc)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
