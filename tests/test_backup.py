import io
import sqlite3
import zipfile

import pytest

from careertracker.db import repository as repo
from careertracker.services import backup as svc
from conftest import player_data


def zip_names(data: bytes) -> set:
    return set(zipfile.ZipFile(io.BytesIO(data)).namelist())


def test_full_backup_contains_database_and_images(db, settings, world):
    settings.club_logos_dir.mkdir(parents=True)
    (settings.club_logos_dir / "1.png").write_bytes(b"png")
    (settings.club_logos_dir / "evil.txt").write_bytes(b"x")
    names = zip_names(svc.full_backup(db, settings))
    assert names == {"careertracker.db", "images/clubs/1.png"}


def test_csv_export_has_every_table(db, world):
    data = svc.csv_export(db)
    assert zip_names(data) == {f"{t}.csv" for t in svc.TABLES}
    clubs = zipfile.ZipFile(io.BytesIO(data)).read("clubs.csv").decode("utf-8-sig")
    assert clubs.splitlines()[0] == "id;name;short_name;country_id"
    assert "Lech Poznań" in clubs


def test_restore_round_trip(db, settings, world):
    backup = svc.full_backup(db, settings)
    with db.connect() as conn:
        repo.add_player(conn, player_data(world["career"]))
    before = svc.restore(db, settings, backup, "kopia.zip")
    with db.connect() as conn:
        assert repo.list_players(conn) == []  # stan z kopii, bez późniejszego zawodnika
    assert before.exists() and "przed-przywroceniem" in before.name
    # kopia sprzed przywrócenia ma zawodnika
    svc.restore(db, settings, before.read_bytes(), before.name)
    with db.connect() as conn:
        assert len(repo.list_players(conn)) == 1


def test_restore_from_plain_db_file(db, settings, world, tmp_path):
    raw = zipfile.ZipFile(io.BytesIO(svc.full_backup(db, settings))).read(svc.DB_NAME)
    svc.restore(db, settings, raw, "careertracker.db")


@pytest.mark.parametrize(
    ("data", "name", "message"),
    [
        (b"", "a.zip", "Wybierz plik"),
        (b"abc", "a.txt", ".zip"),
        (b"not a zip", "a.zip", "Uszkodzony"),
        (b"not sqlite" * 20, "a.db", "SQLite"),
    ],
)
def test_restore_rejects_bad_files(db, settings, world, data, name, message):
    with pytest.raises(ValueError, match=message):
        svc.restore(db, settings, data, name)


def test_restore_rejects_foreign_database(db, settings, world, tmp_path):
    other = tmp_path / "other.db"
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE players (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match="tej aplikacji"):
        svc.restore(db, settings, other.read_bytes(), "other.db")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("inna.db", b"x")
    with pytest.raises(ValueError, match="brakuje"):
        svc.restore(db, settings, buffer.getvalue(), "a.zip")


def test_automatic_backup_once_a_day_and_only_with_data(db, settings):
    db.migrate()
    assert svc.automatic_backup(db, settings) is None  # pusta baza


def test_automatic_backup_rotation(db, settings, world):
    first = svc.automatic_backup(db, settings)
    assert first is not None and svc.AUTOMATIC_NAME.match(first.name)
    assert svc.automatic_backup(db, settings) is None  # dziś już była
    settings.backups_dir.mkdir(exist_ok=True)
    for day in range(1, 15):
        (
            settings.backups_dir / f"careertracker-200001{day:02d}-120000.zip"
        ).write_bytes(b"")
    (settings.backups_dir / "careertracker-20000101-120000-reczna.zip").write_bytes(b"")
    first.unlink()
    svc.automatic_backup(db, settings)
    names = [b["name"] for b in svc.list_backups(settings)]
    automatic = [n for n in names if svc.AUTOMATIC_NAME.match(n)]
    assert len(automatic) == svc.KEEP_AUTOMATIC
    assert "careertracker-20000101-120000-reczna.zip" in names  # ręcznych nie usuwa
    assert svc.backup_path(settings, "../career.db") is None
