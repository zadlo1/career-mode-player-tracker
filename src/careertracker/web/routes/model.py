"""Opis modelu potencjału: ile wie z Twojej bazy i jak wycenia pozycje."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.services.potential import build_model, model_summary
from careertracker.web.deps import Conn
from careertracker.web.templating import render

router = APIRouter()


@router.get("/potential", response_class=HTMLResponse)
def potential_page(request: Request, conn: Conn):
    return render(
        request, "potential.html", {"model": model_summary(build_model(conn))}
    )
