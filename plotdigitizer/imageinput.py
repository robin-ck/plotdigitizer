"""Image files (PNG, JPEG, TIFF, ...) as input.

A plot image is wrapped into a one-page PDF with the image filling the page.
Everything downstream then works unchanged: the figure is a raster figure
(stage 5), page coordinates are PDF points and the raster stage renders the
page at the image's native resolution, so no pixel is lost.

The raster stage works with point-based limits (tick length, marker size),
so the page should be about the figure's printed size. The page size follows
the image's DPI metadata when it is set (72 and 96 are screen defaults, read
as "unknown"), else 150 dpi, and is kept between 4 and 7 inches on its long
side, the range of journal figures.
"""

from __future__ import annotations

from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
MAX_PIXELS = 60_000_000          # decompression-bomb guard
DEFAULT_DPI = 150.0
LONG_SIDE_PT = (288.0, 504.0)    # 4 .. 7 inches


def sniff(head: bytes) -> str | None:
    """File kind from the first bytes: 'pdf', 'image' or None."""
    if head.startswith(b"%PDF-"):
        return "pdf"
    if (head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff")
            or head[:4] in (b"II*\x00", b"MM\x00*") or head.startswith(b"BM")
            or head[:6] in (b"GIF87a", b"GIF89a") or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")):
        return "image"
    return None


def is_image_path(path: str | Path) -> bool:
    p = Path(path)
    if p.suffix.lower() in IMAGE_EXTS:
        return True
    try:
        with open(p, "rb") as f:
            return sniff(f.read(16)) == "image"
    except OSError:
        return False


def image_to_pdf(src: str | Path, dst: str | Path) -> dict:
    """Write a one-page PDF holding the image. Returns page size and image size.

    Raises ValueError for unreadable or oversized images.
    """
    import pymupdf
    try:
        pix = pymupdf.Pixmap(str(src))
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"not a readable image ({e.__class__.__name__})") from e
    w, h = pix.width, pix.height
    if w < 16 or h < 16:
        raise ValueError(f"image too small ({w}x{h} px)")
    if w * h > MAX_PIXELS:
        raise ValueError(f"image too large ({w}x{h} px, max {MAX_PIXELS // 1_000_000} megapixels)")
    xres = pix.xres
    if pix.colorspace is None:
        raise ValueError("image has no colour space (mask only)")
    if pix.colorspace.n not in (1, 3):       # CMYK etc. -> RGB
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    if pix.alpha:                             # transparent background -> white
        pix = _flatten(pix)
    dpi = float(xres or 0)
    if not 50 <= dpi <= 1200 or round(dpi) in (72, 96):
        dpi = DEFAULT_DPI
    s = 72.0 / dpi
    long_side = max(w, h) * s
    lo, hi = LONG_SIDE_PT
    if long_side < lo:
        s *= lo / long_side
    elif long_side > hi:
        s *= hi / long_side
    pw, ph = w * s, h * s
    doc = pymupdf.open()
    page = doc.new_page(width=pw, height=ph)
    page.insert_image(page.rect, pixmap=pix)
    doc.save(str(dst), deflate=True)
    return {"page_size": [round(pw, 3), round(ph, 3)], "image_px": [w, h]}


def _flatten(pix):
    """Composite an image with alpha onto white (RGB or gray, no alpha)."""
    import numpy as np
    import pymupdf
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    col, alpha = a[..., :-1].astype(np.float32), a[..., -1:].astype(np.float32) / 255.0
    out = (col * alpha + 255.0 * (1.0 - alpha)).round().astype(np.uint8)
    cs = pymupdf.csGRAY if out.shape[2] == 1 else pymupdf.csRGB
    return pymupdf.Pixmap(cs, pix.width, pix.height, out.tobytes(), False)


def ensure_pdf(path: str | Path, workdir: str | Path) -> str:
    """``path`` itself if it is a PDF, else a PDF made from the image in ``workdir``."""
    if not is_image_path(path):
        return str(path)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    dst = workdir / (Path(path).stem + ".pdf")
    image_to_pdf(path, dst)
    return str(dst)


def image_figure(page_size) -> dict:
    """The single figure entry for an uploaded image (no caption to find)."""
    w, h = page_size
    return {"number": "1", "page_pdf": 1, "bbox": [0.0, 0.0, round(w, 2), round(h, 2)], "kind": "raster",
            "mixed": False, "caption": "Uploaded image", "caption_bbox": None}
