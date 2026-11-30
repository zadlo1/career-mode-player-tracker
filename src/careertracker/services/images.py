"""Loga klubów i zdjęcia zawodników zapisywane w katalogu danych."""

import hashlib
import io
import re
import unicodedata
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
LOGO_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
PHOTO_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
LOGO_SIZE = 128
PHOTO_SIZE = 256

_SPECIAL = {"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe"}


def slugify(name: str) -> str:
    """Nazwa pliku z nazwy klubu (zgodna z wersją Streamlit)."""
    text = name.strip().lower()
    for char, replacement in _SPECIAL.items():
        text = text.replace(char, replacement)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if not slug:
        slug = "club-" + hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
    return slug


def _to_png(data: bytes, size: int) -> bytes:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("Nie udało się odczytać obrazka.") from error
    image = image.convert("RGBA")
    image.thumbnail((size, size))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _check_size(data: bytes) -> None:
    if not data:
        raise ValueError("Wybierz plik z obrazkiem.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Plik jest za duży (maksymalnie 2 MB).")


class ClubLogos:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def find(self, club: str) -> Path | None:
        slug = slugify(club)
        for extension in (".png", ".svg"):
            path = self.directory / f"{slug}{extension}"
            if path.exists():
                return path
        return None

    def find_by_slug(self, slug: str) -> Path | None:
        if slug != slugify(slug):
            return None
        return self.find(slug)

    def delete(self, club: str) -> bool:
        removed = False
        for extension in (".png", ".svg"):
            path = self.directory / f"{slugify(club)}{extension}"
            if path.exists():
                path.unlink()
                removed = True
        return removed

    def save(self, club: str, data: bytes, filename: str) -> None:
        _check_size(data)
        extension = Path(filename or "").suffix.lower()
        if extension not in LOGO_EXTENSIONS:
            raise ValueError("Obsługiwane formaty: PNG, JPG, WebP i SVG.")
        if extension == ".svg":
            text = data.decode("utf-8", errors="ignore").lower()
            if "<svg" not in text:
                raise ValueError("To nie wygląda na poprawny plik SVG.")
            if "<script" in text or "javascript:" in text:
                raise ValueError("Plik SVG nie może zawierać skryptów.")
            target, content = ".svg", data
        else:
            target, content = ".png", _to_png(data, LOGO_SIZE)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.delete(club)
        (self.directory / f"{slugify(club)}{target}").write_bytes(content)

    def url(self, club) -> str | None:
        """Adres logo z wersją pliku (odświeżenie po podmianie) albo None."""
        if not club:
            return None
        path = self.find(club)
        if path is None:
            return None
        return f"/media/clubs/{slugify(club)}?v={path.stat().st_mtime_ns}"


class PlayerPhotos:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def path(self, player_id: int) -> Path:
        return self.directory / f"{int(player_id)}.png"

    def find(self, player_id: int) -> Path | None:
        path = self.path(player_id)
        return path if path.exists() else None

    def delete(self, player_id: int) -> bool:
        path = self.path(player_id)
        if path.exists():
            path.unlink()
            return True
        return False

    def save(self, player_id: int, data: bytes, filename: str) -> None:
        _check_size(data)
        if Path(filename or "").suffix.lower() not in PHOTO_EXTENSIONS:
            raise ValueError("Obsługiwane formaty: PNG, JPG i WebP.")
        content = _to_png(data, PHOTO_SIZE)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path(player_id).write_bytes(content)

    def url(self, player_id: int) -> str | None:
        path = self.find(player_id)
        if path is None:
            return None
        return f"/media/players/{int(player_id)}?v={path.stat().st_mtime_ns}"
