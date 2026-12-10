"""Barcodes in meal photos, read on the server with zxing-cpp (no AI): EAN-13, EAN-8, UPC-A and UPC-E.

The photo goes through the phone's camera app, so this works on plain http:// on the home network too, unlike live
scanning in the browser (which needs HTTPS).
"""
import io


def read_barcodes(image: bytes) -> list[str]:
    """The product codes visible in the photo, in reading order and without repeats. [] if none, if the image cannot
    be decoded (e.g. HEIC) or if zxing-cpp is missing."""
    try:
        import zxingcpp
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(image))).convert("L")
        f = zxingcpp.BarcodeFormat
        found = zxingcpp.read_barcodes(img, formats=(f.EAN13, f.EAN8, f.UPCA, f.UPCE))
    except Exception as e:
        print(f"[food] barcodes not read: {e!r}", flush=True)
        return []
    out = []
    for r in found:
        code = "".join(c for c in (r.text or "") if c.isdigit())
        if r.format == zxingcpp.BarcodeFormat.UPCE and len(code) in (7, 8):
            code = upce_to_upca(code)
        if code and code not in out:
            out.append(code)
    return out


def upce_to_upca(code: str) -> str:
    """UPC-E (8 digits, or 7 without check digit) expanded to the 12-digit UPC-A the database knows."""
    if len(code) == 7:
        code = "0" + code
    ns, d, check = code[0], code[1:7], code[7] if len(code) == 8 else ""
    last = d[5]
    if last in "012":
        body = d[0:2] + last + "0000" + d[2:5]
    elif last == "3":
        body = d[0:3] + "00000" + d[3:5]
    elif last == "4":
        body = d[0:4] + "00000" + d[4]
    else:
        body = d[0:5] + "0000" + last
    return ns + body + check
