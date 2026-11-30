import io

import pytest
from PIL import Image

from careertracker.services.images import ClubLogos, PlayerPhotos, slugify


def png(size=(400, 300)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Wisła Kraków", "wisla-krakow"),
        ("FC København", "fc-kobenhavn"),
        ("1. FC Köln", "1-fc-koln"),
    ],
)
def test_slugify(name, slug):
    assert slugify(name) == slug


def test_slugify_falls_back_to_hash():
    assert slugify("???").startswith("club-")


def test_logo_is_resized_and_replaced(tmp_path):
    logos = ClubLogos(tmp_path)
    logos.save("Wisła Kraków", png(), "logo.jpg")
    path = logos.find("Wisła Kraków")
    assert path.name == "wisla-krakow.png"
    assert max(Image.open(path).size) == 128
    assert logos.url("Wisła Kraków").startswith("/media/clubs/wisla-krakow?v=")

    logos.save("Wisła Kraków", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "a.svg")
    assert logos.find("Wisła Kraków").suffix == ".svg"
    assert len(list(tmp_path.iterdir())) == 1
    assert logos.delete("Wisła Kraków") and logos.url("Wisła Kraków") is None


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
        ClubLogos(tmp_path).save("Klub", data, filename)


def test_find_by_slug_rejects_paths(tmp_path):
    logos = ClubLogos(tmp_path)
    logos.save("Klub", png(), "a.png")
    assert logos.find_by_slug("klub") is not None
    assert logos.find_by_slug("../klub") is None


def test_photos(tmp_path):
    photos = PlayerPhotos(tmp_path)
    assert photos.url(7) is None
    photos.save(7, png((600, 600)), "me.webp")
    assert max(Image.open(photos.find(7)).size) == 256
    assert photos.url(7).startswith("/media/players/7?v=")
    with pytest.raises(ValueError, match="formaty"):
        photos.save(7, png(), "me.svg")
    assert photos.delete(7) and not photos.delete(7)
