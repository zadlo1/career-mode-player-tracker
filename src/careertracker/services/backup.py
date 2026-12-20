"""Kopie zapasowe: pełna kopia (baza + grafiki) w .zip, eksport tabel do CSV,
przywracanie i automatyczne kopie przy starcie aplikacji."""

import csv
import io
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from careertracker.config import Settings
from careertracker.db.database import SCHEMA_VERSION, Database

DB_NAME = "careertracker.db"
TABLES = (
    "countries",
    "competitions",
    "clubs",
    "club_leagues",
    "careers",
    "career_clubs",
    "team_results",
    "players",
    "seasons",
    "transfers",
    "season_stats",
)
# Tabele, które ma każda wersja bazy (starsze kopie nie mają nowszych tabel).
REQUIRED_TABLES = TABLES[:-1]
KEEP_AUTOMATIC = 10
MAX_RESTORE_BYTES = 200 * 1024 * 1024
BACKUP_NAME = re.compile(r"^careertracker-[0-9]{8}-[0-9]{6}(-[a-z-]+)?\.zip$")
AUTOMATIC_NAME = re.compile(r"^careertracker-[0-9]{8}-[0-9]{6}\.zip$")
IMAGE_NAME = re.compile(r"^images/(clubs|competitions|players)/[0-9]+\.(png|svg)$")


def _snapshot(db: Database) -> bytes:
    """Spójna kopia bazy (API backup SQLite), także gdy aplikacja działa."""
    with db.connect() as source:
        target = sqlite3.connect(":memory:")
        try:
            source.backup(target)
            return target.serialize()
        finally:
            target.close()


def _image_folders(settings: Settings):
    return (
        settings.club_logos_dir,
        settings.competition_logos_dir,
        settings.player_photos_dir,
    )


def _images(settings: Settings):
    for folder in _image_folders(settings):
        if folder.exists():
            for path in sorted(folder.iterdir()):
                name = f"images/{folder.name}/{path.name}"
                if IMAGE_NAME.match(name):
                    yield name, path


def full_backup(db: Database, settings: Settings) -> bytes:
    """Zip z bazą i grafikami (logo klubów, zdjęcia zawodników)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(DB_NAME, _snapshot(db))
        for name, path in _images(settings):
            archive.write(path, name)
    return buffer.getvalue()


def csv_export(db: Database) -> bytes:
    """Zip z tabelami w CSV (UTF-8 z BOM, żeby Excel czytał polskie znaki)."""
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive,
        db.connect() as conn,
    ):
        for table in TABLES:
            cursor = conn.execute(f"SELECT * FROM {table} ORDER BY id")
            text = io.StringIO()
            writer = csv.writer(text, delimiter=";")
            writer.writerow([c[0] for c in cursor.description])
            writer.writerows(cursor)
            archive.writestr(f"{table}.csv", "﻿" + text.getvalue())
    return buffer.getvalue()


def backup_filename(suffix: str = "") -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"careertracker-{stamp}{'-' + suffix if suffix else ''}.zip"


# ---------- kopie automatyczne ----------


def list_backups(settings: Settings) -> list[dict]:
    folder = settings.backups_dir
    if not folder.exists():
        return []
    files = [p for p in folder.iterdir() if BACKUP_NAME.match(p.name)]
    return [
        {
            "name": p.name,
            "size": p.stat().st_size,
            "time": datetime.fromtimestamp(p.stat().st_mtime),
        }
        for p in sorted(files, key=lambda p: p.name, reverse=True)
    ]


def backup_path(settings: Settings, name: str) -> Path | None:
    if not BACKUP_NAME.match(name):
        return None
    path = settings.backups_dir / name
    return path if path.exists() else None


def save_backup(db: Database, settings: Settings, suffix: str = "") -> Path:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    path = settings.backups_dir / backup_filename(suffix)
    path.write_bytes(full_backup(db, settings))
    return path


def _has_data(db: Database) -> bool:
    with db.connect() as conn:
        return bool(
            conn.execute("SELECT EXISTS (SELECT 1 FROM careers)").fetchone()[0]
            or conn.execute("SELECT EXISTS (SELECT 1 FROM clubs)").fetchone()[0]
        )


def automatic_backup(db: Database, settings: Settings) -> Path | None:
    """Kopia przy starcie: najwyżej jedna dziennie, ostatnie 10 zostaje."""
    if not settings.db_path.exists() or not _has_data(db):
        return None
    today = datetime.now().strftime("%Y%m%d")
    automatic = [b for b in list_backups(settings) if AUTOMATIC_NAME.match(b["name"])]
    if any(b["name"].startswith(f"careertracker-{today}-") for b in automatic):
        return None
    path = save_backup(db, settings)
    automatic = [b for b in list_backups(settings) if AUTOMATIC_NAME.match(b["name"])]
    for old in automatic[KEEP_AUTOMATIC:]:
        (settings.backups_dir / old["name"]).unlink()
    return path


# ---------- przywracanie ----------


def _validate_db(path: Path) -> None:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise ValueError("To nie jest plik bazy SQLite.") from error
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Plik bazy jest uszkodzony.")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    except sqlite3.DatabaseError as error:
        raise ValueError("To nie jest plik bazy SQLite.") from error
    finally:
        conn.close()
    if not set(REQUIRED_TABLES) <= tables or not 1 <= version <= SCHEMA_VERSION:
        raise ValueError(
            "To nie jest kopia bazy tej aplikacji (albo pochodzi z nowszej wersji)."
        )


def restore(db: Database, settings: Settings, data: bytes, filename: str) -> Path:
    """Przywraca bazę (i grafiki z .zip). Najpierw zapisuje kopię obecnego stanu.

    Zwraca ścieżkę kopii zrobionej przed przywróceniem.
    """
    if not data:
        raise ValueError("Wybierz plik kopii (.zip albo .db).")
    if len(data) > MAX_RESTORE_BYTES:
        raise ValueError("Plik jest za duży.")
    images = {}
    if filename.lower().endswith(".zip"):
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
            names = set(archive.namelist())
            if DB_NAME not in names:
                raise ValueError(f"W pliku .zip brakuje {DB_NAME}.")
            db_bytes = archive.read(DB_NAME)
            images = {n: archive.read(n) for n in names if IMAGE_NAME.match(n)}
        except zipfile.BadZipFile as error:
            raise ValueError("Uszkodzony plik .zip.") from error
    elif filename.lower().endswith(".db"):
        db_bytes = data
    else:
        raise ValueError("Wybierz plik .zip (pełna kopia) albo .db (sama baza).")

    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder) / DB_NAME
        candidate.write_bytes(db_bytes)
        _validate_db(candidate)
        before = save_backup(db, settings, "przed-przywroceniem")
        source = sqlite3.connect(candidate)
        try:
            with db.connect() as target:
                source.backup(target)
        finally:
            source.close()

    if images:
        for folder in _image_folders(settings):
            if folder.exists():
                for path in folder.iterdir():
                    path.unlink()
        for name, content in images.items():
            target = settings.data_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

    db.migrate()
    return before
