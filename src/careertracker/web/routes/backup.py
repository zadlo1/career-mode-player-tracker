"""Kopia zapasowa: pobieranie, eksport CSV i przywracanie."""

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.datastructures import UploadFile

from careertracker.services import backup as svc
from careertracker.web.templating import redirect, render

router = APIRouter(prefix="/backup")


def _parts(request: Request):
    return request.app.state.db, request.app.state.settings


def _context(request: Request) -> dict:
    _, settings = _parts(request)
    return {
        "backups": svc.list_backups(settings),
        "data_dir": settings.data_dir.resolve(),
        "keep": svc.KEEP_AUTOMATIC,
    }


@router.get("", response_class=HTMLResponse)
def backup_page(request: Request):
    return render(request, "backup.html", _context(request))


def _download(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/full.zip")
def download_full(request: Request):
    db, settings = _parts(request)
    return _download(svc.full_backup(db, settings), svc.backup_filename())


@router.get("/csv.zip")
def download_csv(request: Request):
    db, _ = _parts(request)
    return _download(svc.csv_export(db), f"careertracker-csv-{date.today()}.zip")


@router.get("/files/{name}")
def download_saved(request: Request, name: str):
    _, settings = _parts(request)
    path = svc.backup_path(settings, name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="application/zip", filename=name)


@router.post("/now", response_class=HTMLResponse)
def backup_now(request: Request):
    db, settings = _parts(request)
    path = svc.save_backup(db, settings, "reczna")
    return redirect("/backup", f"Zapisano kopię: {path.name}")


@router.post("/restore", response_class=HTMLResponse)
async def restore(request: Request):
    db, settings = _parts(request)
    form = await request.form()
    upload = form.get("file")
    try:
        if not form.get("confirm"):
            raise ValueError("Zaznacz potwierdzenie, że chcesz zastąpić obecne dane.")
        if not isinstance(upload, UploadFile):
            raise ValueError("Wybierz plik kopii (.zip albo .db).")
        before = svc.restore(db, settings, await upload.read(), upload.filename or "")
    except ValueError as error:
        context = _context(request) | {"errors": [str(error)]}
        return render(request, "backup.html", context, status_code=422)
    return redirect(
        "/backup", f"Przywrócono dane. Poprzedni stan zapisano jako {before.name}."
    )
