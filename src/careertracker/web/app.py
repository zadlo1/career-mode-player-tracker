from contextlib import asynccontextmanager, suppress
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from careertracker import __version__
from careertracker.config import Settings, load_settings
from careertracker.db.database import Database
from careertracker.services.backup import automatic_backup
from careertracker.services.images import ClubLogos, CompetitionLogos, PlayerPhotos
from careertracker.web.routes import (
    backup,
    careers,
    catalog,
    home,
    media,
    model,
    players,
    profile,
    rankings,
    season_update,
)
from careertracker.web.templating import WEB_DIR, templates


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db.migrate()
        # brak miejsca na kopię nie może blokować startu aplikacji
        with suppress(OSError):
            automatic_backup(app.state.db, settings)
        yield

    app = FastAPI(title="Career Mode Tracker", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.state.logos = ClubLogos(settings.club_logos_dir)
    app.state.competition_logos = CompetitionLogos(settings.competition_logos_dir)
    app.state.photos = PlayerPhotos(settings.player_photos_dir)

    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    for module in (
        home,
        players,
        rankings,
        season_update,
        careers,
        catalog,
        model,
        backup,
        profile,
        media,
    ):
        app.include_router(module.router)

    @app.get("/status", response_class=HTMLResponse)
    def status(request: Request):
        """Fragment HTML podmieniany przez HTMX (sprawdzenie połączenia)."""
        context = {"time": datetime.now().strftime("%H:%M:%S")}
        return templates.TemplateResponse(request, "partials/status.html", context)

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__}

    return app


app = create_app()
