import io

import pytest
from PIL import Image

from careertracker.services.images import ClubLogos, PlayerPhotos


def png(size=(400, 300)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return buffer.getvalue()


def test_logo_is_resized_and_replaced(tmp_path):
    logos = ClubLogos(tmp_path)
    logos.save(4, png(), "logo.jpg")
    path = logos.find(4)
    assert path.name == "4.png"
    assert max(Image.open(path).size) == 128
    assert logos.url(4).startswith("/media/clubs/4?v=")

    logos.save(4, b"<svg xmlns='http://www.w3.org/2000/svg'/>", "a.svg")
    assert logos.find(4).suffix == ".svg"
    assert len(list(tmp_path.iterdir())) == 1
    assert logos.delete(4) and logos.url(4) is None
    assert logos.url(None) is None


@pytest.mark.parametrize(
    ("data", "filename", "message"),
    [
        (b"", "a.png", "Wybierz plik"),
        (b"x" * (2 * 1024 * 1024 + 1), "a.png", "za duży"),
        (b"abc", "a.gif", "formaty"),
        (b"not an image", "a.png", "odczytać"),
        (b"<html></html>", "a.svg", "SVG"),
        (b"<svg><script>alert(1)</script></svg>", "a.svg", "skryptów"),
    ],
)
def test_invalid_logos(tmp_path, data, filename, message):
    with pytest.raises(ValueError, match=message):
        ClubLogos(tmp_path).save(1, data, filename)


def test_photos(tmp_path):
    photos = PlayerPhotos(tmp_path)
    assert photos.url(7) is None
    photos.save(7, png((600, 600)), "me.webp")
    assert max(Image.open(photos.find(7)).size) == 256
    assert photos.url(7).startswith("/media/players/7?v=")
    with pytest.raises(ValueError, match="formaty"):
        photos.save(7, png(), "me.svg")
    assert photos.delete(7) and not photos.delete(7)


def test_competition_logos_use_own_folder_and_url(tmp_path):
    from careertracker.services.images import CompetitionLogos

    logos = CompetitionLogos(tmp_path / "competitions")
    logos.save(3, png(), "liga.png")
    assert logos.url(3).startswith("/media/competitions/3?v=")
    assert ClubLogos(tmp_path / "clubs").url(3) is None  # osobne katalogi
    assert logos.delete(3) and logos.url(3) is None
