"""Plot images (PNG, JPEG, ...) as input: wrapped into a one-page PDF, raster stage."""

import copy
import json
import subprocess
import sys

import pytest

pytest.importorskip("cv2")

from plotdigitizer.imageinput import image_to_pdf, sniff  # noqa: E402
from plotdigitizer.pipeline import digitize  # noqa: E402


@pytest.fixture(scope="module")
def imagefig(rasterfig, tmp_path_factory):
    """The synthetic raster figure as a bare PNG, with the card moved to image-page pt."""
    import pymupdf
    pdf, card, exp = rasterfig
    d = tmp_path_factory.mktemp("img")
    doc = pymupdf.open(pdf)
    info = doc[0].get_image_info(xrefs=True)[0]
    png = d / "fig4.png"
    png.write_bytes(doc.extract_image(info["xref"])["image"])
    x0, y0, x1, _ = info["bbox"]
    page = image_to_pdf(png, d / "probe.pdf")["page_size"]
    s = page[0] / (x1 - x0)

    def move(b):
        return [round((b[0] - x0) * s, 2), round((b[1] - y0) * s, 2),
                round((b[2] - x0) * s, 2), round((b[3] - y0) * s, 2)]

    c = copy.deepcopy(card)
    c["paper"]["pdf"] = str(png)
    c["figure"] = {"number": "1", "page_pdf": 1}          # kind left out: images are raster
    for p in c["panels"]:
        p["bbox_pt"] = move(p["bbox_pt"])
        if "legend" in p:
            p["legend"]["bbox_pt"] = move(p["legend"]["bbox_pt"])
    return png, c, exp


def test_sniff():
    assert sniff(b"%PDF-1.7") == "pdf"
    assert sniff(b"\x89PNG\r\n\x1a\n") == "image"
    assert sniff(b"\xff\xd8\xff\xe0") == "image"
    assert sniff(b"II*\x00") == "image"
    assert sniff(b"<html>") is None


def test_image_to_pdf_rejects_garbage(tmp_path):
    bad = tmp_path / "x.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nnot really")
    with pytest.raises(ValueError):
        image_to_pdf(bad, tmp_path / "x.pdf")


def test_transparent_png_on_white(tmp_path):
    import numpy as np
    import pymupdf
    a = np.zeros((40, 60, 4), np.uint8)          # fully transparent black
    pix = pymupdf.Pixmap(pymupdf.csRGB, 60, 40, a.tobytes(), True)
    pix.save(tmp_path / "t.png")
    image_to_pdf(tmp_path / "t.png", tmp_path / "t.pdf")
    out = pymupdf.open(tmp_path / "t.pdf")[0].get_pixmap()
    assert min(out.samples) > 250                 # white, not black


def test_digitize_png(imagefig, tmp_path):
    png, card, exp = imagefig
    res = digitize(str(png), card, tmp_path)
    assert (res["outdir"] / "source.pdf").exists()
    assert len(res["rows"]) == 39                 # same as the PDF-embedded version
    may = sorted((r["x_value"], r["y_value"]) for r in res["rows"] if r["series"] == "May")
    for (x, y), ex, ey in zip(may, sorted(exp["a"]["May"]["x"]), sorted(exp["a"]["May"]["y"])):
        assert abs(x - ex) < 0.005 * 200 and abs(y - ey) < 0.005 * 21   # as test_raster


def test_cli_list_figures_image(imagefig):
    png, _, _ = imagefig
    out = subprocess.run([sys.executable, "-m", "plotdigitizer.cli", "list-figures", str(png), "--json"],
                         capture_output=True, text=True, check=True).stdout
    figs = json.loads(out)
    assert len(figs) == 1 and figs[0]["kind"] == "raster" and figs[0]["page_pdf"] == 1


def test_web_upload_image(imagefig, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from plotdigitizer.web.app import create_app
    from plotdigitizer.web.config import Config
    png, card, _ = imagefig
    with TestClient(create_app(Config(data_root=tmp_path / "data"))) as c:
        with open(png, "rb") as f:
            r = c.post("/api/sessions", files={"file": ("fig4.png", f, "image/png")}, data={"citekey": "Img2026"})
        assert r.status_code == 201, r.text
        s = r.json()
        assert s["n_pages"] == 1 and [f["number"] for f in s["figures"]] == ["1"]
        assert s["figures"][0]["kind"] == "raster"
        t = s["token"]
        assert c.get(f"/api/s/{t}/pages/1.png").status_code == 200
        r = c.post(f"/api/s/{t}/detect", json={"page": 1, "bbox": card["panels"][1]["bbox_pt"]})
        assert r.status_code == 200 and r.json()["method"] == "raster", r.text
        wc = copy.deepcopy(card)
        wc.pop("paper")
        r = c.post(f"/api/s/{t}/figures/1/extract", json={"card": wc})
        assert r.status_code == 200, r.text
        # broken image: clean 400, no session left behind
        r = c.post("/api/sessions", files={"file": ("x.png", b"\x89PNG\r\n\x1a\ngarbage", "image/png")})
        assert r.status_code == 400
        r = c.post("/api/sessions", files={"file": ("x.txt", b"hello world, not a file", "text/plain")})
        assert r.status_code == 400
