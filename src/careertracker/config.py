"""Ustawienia aplikacji: gdzie leżą baza i grafiki."""

import os
from dataclasses import dataclass
from pathlib import Path

DATA_DIR_ENV = "CAREERTRACKER_DATA_DIR"


@dataclass(frozen=True)
class Settings:
    data_dir: Path

    @property
    def db_path(self) -> Path:
        # Inna nazwa niż w wersji Streamlit (career.db), bo schemat jest inny.
        return self.data_dir / "careertracker.db"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def club_logos_dir(self) -> Path:
        return self.data_dir / "images" / "clubs"

    @property
    def competition_logos_dir(self) -> Path:
        return self.data_dir / "images" / "competitions"

    @property
    def player_photos_dir(self) -> Path:
        return self.data_dir / "images" / "players"


def load_settings(data_dir: Path | str | None = None) -> Settings:
    """Katalog danych: argument, zmienna CAREERTRACKER_DATA_DIR albo ./data."""
    chosen = data_dir or os.environ.get(DATA_DIR_ENV) or Path.cwd() / "data"
    return Settings(Path(chosen))
