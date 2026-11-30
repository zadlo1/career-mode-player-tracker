import pytest
from fastapi.testclient import TestClient

from careertracker.config import Settings
from careertracker.db import repository as repo
from careertracker.db.database import Database
from careertracker.web.app import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "data")


@pytest.fixture
def db(settings):
    return Database(settings.db_path)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def player_data(**overrides):
    values = {
        "name": "Jan Kowalski",
        "display_name": None,
        "position": "ST",
        "nationality": "PL",
        "game": 26,
        "managed_club": "Lech Poznań",
        "original_club": "Wisła Kraków",
        "is_generated": False,
    }
    return repo.PlayerData(**(values | overrides))


def season_data(season="2026/27", age=18, ovr=62, value=800_000, **overrides):
    values = {
        "season": season,
        "position": "ST",
        "age": age,
        "ovr": ovr,
        "value_eur": value,
        "matches": 30,
        "goals": 10,
        "assists": 4,
    }
    return repo.SeasonData(**(values | overrides))
