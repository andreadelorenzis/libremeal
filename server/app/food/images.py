"""Product photos for My foods, by barcode.

The server asks Open Food Facts for the front photo the first time it is needed and keeps a copy in data/images, so
later views work offline and Open Food Facts is asked once per product. The browser never contacts Open Food Facts.
Photos are CC BY-SA (attribution shown in the app). When Open Food Facts has none, a meal photo in which the barcode
was read can stand in (the user's own photo: no attribution). With the "product_images" preference off nothing
leaves the server and only the user's photos are shown.
"""
import os
import time

import httpx

from .. import config, prefs
from .search import barcode_candidates

OFF_PRODUCT = "https://world.openfoodfacts.org/api/v2/product/{code}?fields=image_front_url,image_front_small_url"
RETRY_NONE_S = 30 * 86400        # Open Food Facts had no photo: ask again after a month
MAX_BYTES = 3 * 1024 * 1024
_transport: httpx.BaseTransport | None = None      # tests swap in a fake transport


def images_dir():
    d = config.DATA_DIR / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _code(code: str) -> str | None:
    ids = barcode_candidates(code)
    return ids[0] if ids else None


def _user_agent() -> str:
    return f"LibreMeal/{os.environ.get('APP_VERSION', 'dev')} (self-hosted; github.com/andreadelorenzis/libremeal)"


class OffDown(Exception):
    """Open Food Facts did not answer: ask again next time."""


def fetch_off(code: str) -> bytes | None:
    """Front photo from Open Food Facts, or None if it has none. OffDown if it does not answer."""
    try:
        with httpx.Client(timeout=10, transport=_transport, headers={"User-Agent": _user_agent()},
                          follow_redirects=True) as c:
            r = c.get(OFF_PRODUCT.format(code=code))
            if r.status_code == 404:
                return None                          # unknown product
            if r.status_code != 200:
                raise OffDown(f"HTTP {r.status_code}")
            product = (r.json() or {}).get("product") or {}
            url = product.get("image_front_url") or product.get("image_front_small_url")
            if not url or not url.startswith("https://"):
                return None
            img = c.get(url)
            if img.status_code != 200 or not img.headers.get("content-type", "").startswith("image/"):
                return None
            return img.content if len(img.content) <= MAX_BYTES else None
    except (httpx.HTTPError, ValueError) as e:
        print(f"[food] Open Food Facts image of {code} not fetched: {e!r}", flush=True)
        raise OffDown(str(e)) from e


def product_image(code: str) -> tuple[bytes, str] | None:
    """(JPEG bytes, source) for the product: source "off" (Open Food Facts) or "photo" (a meal photo of the user).
    None: placeholder."""
    code = _code(code)
    if not code:
        return None
    d = images_dir()
    off, none, photo = d / f"{code}.jpg", d / f"{code}.none", d / f"{code}.photo.jpg"
    if off.exists():
        return off.read_bytes(), "off"
    stale = not none.exists() or time.time() - none.stat().st_mtime > RETRY_NONE_S
    if stale and prefs.get("product_images"):
        try:
            data = fetch_off(code)
        except OffDown:
            data = False
        if data:
            off.write_bytes(data)
            none.unlink(missing_ok=True)
            return data, "off"
        if data is None:
            none.write_text("")                      # it has none: not asked again for a month
    if photo.exists():
        return photo.read_bytes(), "photo"
    return None


def remember_photo(code: str, image: bytes, mime: str) -> None:
    """A meal photo where this barcode was read: kept as the product's picture, shown when Open Food Facts has none.
    Shrunk to 600 px; never replaces one already kept."""
    code = _code(code)
    if not code:
        return
    path = images_dir() / f"{code}.photo.jpg"
    if path.exists():
        return
    try:
        import io
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(image))).convert("RGB")
        img.thumbnail((600, 600))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        path.write_bytes(buf.getvalue())
    except Exception as e:
        print(f"[food] meal photo not kept for {code}: {e!r}", flush=True)
