import pytest
from fastapi.testclient import TestClient

from careertracker.config import Settings
from careertracker.db import catalog as cat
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


def country_id(conn, code: str) -> int:
    return conn.execute("SELECT id FROM countries WHERE code = ?", (code,)).fetchone()[
        0
    ]


@pytest.fixture
def world(db):
    """Polska z Ekstraklasą, I ligą i pucharem, Liga Mistrzów, dwa kluby i kariera."""
    with db.connect() as conn:
        pl = country_id(conn, "PL")
        ids = {
            "pl": pl,
            "eng": country_id(conn, "GB-ENG"),
            "ekstraklasa": cat.add_competition(
                conn, cat.CompetitionData("Ekstraklasa", "league", pl, 1)
            ),
            "first_league": cat.add_competition(
                conn, cat.CompetitionData("I liga", "league", pl, 2)
            ),
            "cup": cat.add_competition(
                conn, cat.CompetitionData("Puchar Polski", "cup", pl)
            ),
            "ucl": cat.add_competition(
                conn,
                cat.CompetitionData(
                    "Liga Mistrzów", "continental", None, None, "Europa"
                ),
            ),
            "lech": cat.add_club(conn, cat.ClubData("Lech Poznań", pl, "LPO")),
            "wisla": cat.add_club(conn, cat.ClubData("Wisła Kraków", pl)),
        }
        cat.set_club_league(conn, ids["lech"], ids["ekstraklasa"], "2026/27")
        ids["career"] = cat.add_career(conn, cat.CareerData(26, "Jan Trener", pl))
        cat.set_career_club(conn, ids["career"], ids["lech"], "2026/27")
    return ids


def player_data(career_id, **overrides):
    values = {
        "career_id": career_id,
        "name": "Jan Kowalski",
        "display_name": None,
        "position": "ST",
        "nationality_id": None,
        "origin_club_id": None,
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
