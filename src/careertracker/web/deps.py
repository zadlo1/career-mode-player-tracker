"""Dostęp do bazy i grafik z poziomu tras (obiekty trzymane w app.state)."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from careertracker.db.database import Database
from careertracker.services.images import ClubLogos, CompetitionLogos, PlayerPhotos


def database(request: Request) -> Database:
    return request.app.state.db


def connection(request: Request) -> Iterator[sqlite3.Connection]:
    with database(request).connect() as conn:
        yield conn


def logos(request: Request) -> ClubLogos:
    return request.app.state.logos


def competition_logos(request: Request) -> CompetitionLogos:
    return request.app.state.competition_logos


def photos(request: Request) -> PlayerPhotos:
    return request.app.state.photos


async def form_data(request: Request) -> dict:
    """Pola formularza jako zwykły słownik (bez plików)."""
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


Conn = Annotated[sqlite3.Connection, Depends(connection)]
Logos = Annotated[ClubLogos, Depends(logos)]
CompetitionLogosDep = Annotated[CompetitionLogos, Depends(competition_logos)]
Photos = Annotated[PlayerPhotos, Depends(photos)]
