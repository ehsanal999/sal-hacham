"""Product image export parsing (Open Food Facts), no network."""
from __future__ import annotations

import pytest

from pipeline import images

IMG = "https://images.openfoodfacts.org/images/products/729/000/004/2435/front_he.12.200.jpg"
HEADER = "code\turl\tproduct_name\timage_url\timage_small_url\n"


def line(code, img=IMG, name="חלב"):
    return f"{code}\thttp://x\t{name}\thttps://x/full.jpg\t{img}\n"


def test_reads_code_and_small_image():
    assert list(images.iter_images([HEADER, line("7290000042435")])) == [("7290000042435", IMG)]


def test_barcodes_are_padded_like_ours():
    # Same rule as the price pipeline: UPC-A (12 digits) is stored as 13.
    assert [c for c, _ in images.iter_images([HEADER, line("742259241895")])] == ["0742259241895"]


def test_quotes_are_ordinary_characters():
    rows = [HEADER, line("7290000042435", name='"חלב 3%'), line("7290013027399")]
    assert len(list(images.iter_images(rows))) == 2


@pytest.mark.parametrize("img", ["", "http://images.openfoodfacts.org/images/products/1/front.200.jpg",
                                 "https://evil.example/images/products/1/front.200.jpg",
                                 'https://images.openfoodfacts.org/images/products/1/"onerror=x.jpg'])
def test_only_https_images_from_the_projects_servers(img):
    assert list(images.iter_images([HEADER, line("7290000042435", img)])) == []


def test_changed_export_layout_is_an_error():
    with pytest.raises(RuntimeError, match="image_small_url"):
        list(images.iter_images(["code\tname\n"]))


def test_food_first_and_other_sources_optional(monkeypatch):
    def fake(url, wanted):
        if "beauty" in url:
            raise OSError("down")
        return {"A": "food"} if "openfoodfacts" in url else {"A": "products", "B": "products"}
    monkeypatch.setattr(images, "fetch_images", fake)
    assert images.collect({"A", "B"}) == {"A": "food", "B": "products"}


def test_food_export_is_required(monkeypatch):
    def down(url, wanted):
        raise OSError("down")
    monkeypatch.setattr(images, "fetch_images", down)
    with pytest.raises(OSError):
        images.collect({"A"})
