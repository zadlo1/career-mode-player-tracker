"""Pliki z katalogu danych: loga klubów i zdjęcia zawodników."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from careertracker.web.deps import CompetitionLogosDep, Logos, Photos

router = APIRouter(prefix="/media")

HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
}


@router.get("/clubs/{club_id}")
def club_logo(club_id: int, logos_: Logos):
    path = logos_.find(club_id)
    if path is None:
        raise HTTPException(404)
    media_type = "image/svg+xml" if path.suffix == ".svg" else "image/png"
    return FileResponse(path, media_type=media_type, headers=HEADERS)


@router.get("/competitions/{competition_id}")
def competition_logo(competition_id: int, logos_: CompetitionLogosDep):
    path = logos_.find(competition_id)
    if path is None:
        raise HTTPException(404)
    media_type = "image/svg+xml" if path.suffix == ".svg" else "image/png"
    return FileResponse(path, media_type=media_type, headers=HEADERS)


@router.get("/players/{player_id}")
def player_photo(player_id: int, photos_: Photos):
    path = photos_.find(player_id)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/png", headers=HEADERS)
