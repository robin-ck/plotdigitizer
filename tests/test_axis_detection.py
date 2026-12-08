"""Axis-line and tick detection on common plot styles (vector and rendered)."""

import pytest

pymupdf = pytest.importorskip("pymupdf")
matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402

from plotdigitizer import raster, vector  # noqa: E402

# 4 x 3 in figure: frame x 36..259.2 pt, y 25.9..192.2 pt (page coordinates)
BOTTOM, LEFT = 192.2, 36.0
LOOSE = (0, 0, 288, 216)
INSIDE = (40, 30, 255, 188)          # user box a few pt inside the frame

STYLES = {
    "default": lambda ax: None,
    "mirrored": lambda ax: ax.tick_params(top=True, right=True),
    "long_ticks": lambda ax: ax.tick_params(length=8),
    "thick": lambda ax: ([s.set_linewidth(2.5) for s in ax.spines.values()], ax.tick_params(width=2.5)),
}


def _pdf(tmp_path, style):
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2, 3, 4], [3, 1, 4, 2], "o")
    ax.set_xlim(0, 5)
    ax.set_ylim(0, 5)
    STYLES[style](ax)
    p = tmp_path / f"{style}.pdf"
    fig.savefig(p)
    plt.close(fig)
    return pymupdf.open(p)


def _check(det, n=6):
    assert det["x"]["coord"] == pytest.approx(BOTTOM, abs=0.5)
    assert det["y"]["coord"] == pytest.approx(LEFT, abs=0.5)
    assert len(det["x"]["major"]) == n and len(det["y"]["major"]) == n


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("bbox", [LOOSE, INSIDE], ids=["loose", "inside"])
def test_vector(tmp_path, style, bbox):
    if style == "long_ticks" and bbox == INSIDE:
        pytest.skip("8 pt outward ticks reach past the box margin")
    pg = _pdf(tmp_path, style)[0]
    _check(vector.detect_ticks(pg.get_drawings(), bbox))


@pytest.mark.parametrize("style", STYLES)
def test_raster(tmp_path, style):
    src = _pdf(tmp_path, style)[0]
    doc = pymupdf.open()
    pg = doc.new_page(width=src.rect.width, height=src.rect.height)
    pg.insert_image(pg.rect, stream=src.get_pixmap(dpi=200).tobytes("png"))
    _check(raster.detect_ticks(pg, pg.get_drawings(), LOOSE))


def test_raster_tinted_panel(tmp_path):
    """ggplot2 default look: grey panel, white grid, no axis line, ticks outside."""
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([1, 2, 3, 4], [3, 1, 4, 2], "o", color="k")
    ax.set_xlim(0, 5)
    ax.set_ylim(0, 5)
    ax.set_facecolor("#ebebeb")
    ax.grid(True, color="white", lw=1.2)
    ax.tick_params(color="#333333", length=2.75)
    for sp in ax.spines.values():
        sp.set_visible(False)
    p = tmp_path / "gg.pdf"
    fig.savefig(p)
    plt.close(fig)
    src = pymupdf.open(p)[0]
    doc = pymupdf.open()
    pg = doc.new_page(width=288, height=216)
    pg.insert_image(pg.rect, stream=src.get_pixmap(dpi=200).tobytes("png"))
    det = raster.detect_ticks(pg, [], INSIDE)
    assert det["x"]["coord"] == pytest.approx(BOTTOM, abs=1.2)
    assert det["y"]["coord"] == pytest.approx(LEFT, abs=1.2)
    step = (259.2 - LEFT) / 5
    assert det["x"]["major"] == pytest.approx([LEFT + k * step for k in range(6)], abs=0.5)
    assert len(det["y"]["major"]) == 6


def test_clip_keeps_long_lines_only():
    box = (0, 0, 100, 100)
    assert vector._clip((-50, 10, 150, 10), box) == (0, 10, 100, 10)
    assert vector._clip((-50, 200, 150, 200), box) is None
    segs = []
    vector._keep_seg(segs, (95, 50, 105, 50), box, (), (), 30)   # short piece leaving the box
    assert segs == []
