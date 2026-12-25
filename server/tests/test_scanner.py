"""Barcode scanner (#25): the codes the browser sends, and the decoder served by the server itself. The JS helpers run
in Node, when there is one (GitHub's runners have it)."""
import json
import shutil
import subprocess

import pytest

from app import config
from app.food import barcodes, search

from .test_barcodes import local_db  # noqa: F401  (fixture)

SCAN = config.WEB_DIR / "nx" / "scan.js"


def test_lookup_with_8_12_and_13_digits(client, local_db):                        # noqa: F811
    for code, name in (("8002330009618", "Pizza Margherita"), ("012345678905", "Peanut butter"),
                       ("0012345678905", "Peanut butter")):
        assert client.get(f"/api/food/foods/{code}").json()["name"] == name
    assert search.barcode_candidates("96385074") == ["96385074"]
    assert client.get("/api/food/foods/96385074").status_code == 404


def test_decoder_is_served_by_the_app(client):
    r = client.get("/nx/vendor/zxing_reader.wasm")
    assert r.status_code == 200 and r.content[:4] == b"\0asm" and r.headers["content-type"] == "application/wasm"
    assert client.get("/nx/vendor/zxing.js").status_code == 200


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_codes_are_normalized_like_on_the_server():
    src = SCAN.read_text(encoding="utf-8")
    helpers = src[src.index("// ---------- codes"):src.index("// ---------- decoders")]
    cases = [["ean_13", "8002330009618"], ["EAN13", "8002330009619"], ["ean_8", "96385074"], ["UPCA", "012345678905"],
             ["upc_e", "04252614"], ["UPCE", "042100005264"], ["EAN13", "0042100005264"], ["qr_code", "https://x.y/1"]]
    run = f"{helpers}\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([f, c]) => productCode(f, c))));"
    out = subprocess.run(["node", "--input-type=module", "-e", run], capture_output=True, text=True, check=True).stdout
    upce = "0" + barcodes.upce_to_upca("04252614")
    assert json.loads(out) == ["8002330009618", None, "96385074", "0012345678905", upce, upce, upce, None]
