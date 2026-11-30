"""Pliki z katalogu danych: loga klubów i zdjęcia zawodników."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from careertracker.web.deps import Logos, Photos

router = APIRouter(prefix="/media")

HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
}


@router.get("/clubs/{slug}")
def club_logo(slug: str, logos_: Logos):
    path = logos_.find_by_slug(slug)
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
