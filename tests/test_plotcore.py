"""Tests für plotcore (ohne GUI, ohne Plotter)."""

from pathlib import Path

import pytest

from schneidplot import plotcore

EXAMPLES = Path(__file__).parent.parent / "examples"


def square(size=10.0, x=0.0, y=0.0):
    return ([(x, y), (x + size, y), (x + size, y + size), (x, y + size), (x, y)], True)


# --- SVG ------------------------------------------------------------------ #


def test_svg_size_in_mm():
    polys, warnings = plotcore.load_svg(str(EXAMPLES / "test_F.svg"))
    x0, y0, x1, y1 = plotcore.bbox(polys)
    assert (x0, y0) == (0, 0)
    # F ist 40 mm breit, 60 mm hoch. Plotter: X = Vorschub (SVG-Höhe), Y = quer (SVG-Breite)
    assert x1 == pytest.approx(60, abs=0.01)
    assert y1 == pytest.approx(40, abs=0.01)
    assert warnings == []


def test_svg_orientation_front_view():
    """SVG oben -> Plotter großes X, SVG links -> Plotter großes Y (Ursprung unten rechts)."""
    polys, _ = plotcore.load_svg(str(EXAMPLES / "test_F.svg"))
    pts = polys[0][0]
    # Die SVG-Ecke (0,0) = oben links des F liegt beim Plotter bei max X und max Y
    assert any(x == pytest.approx(60, abs=0.01) and y == pytest.approx(40, abs=0.01) for x, y in pts)


def test_svg_text_warning():
    polys, warnings = plotcore.load_svg(str(EXAMPLES / "formen.svg"))
    assert len(polys) == 3
    assert any("Text" in w for w in warnings)


def test_svg_curve_segmentation():
    polys, _ = plotcore.load_svg(str(EXAMPLES / "formen.svg"), segment_mm=0.5)
    circle = max(polys, key=lambda p: len(p[0]))
    # Kreis r=10 mm -> Umfang ~62.8 mm -> ~126 Segmente à 0.5 mm
    assert 100 < len(circle[0]) < 160
    assert circle[1] is True


# --- HPGL erzeugen / einlesen --------------------------------------------- #


def test_to_hpgl_units_and_frame():
    h = plotcore.to_hpgl([square(10)], step_mm=0.025, overcut_mm=0)
    assert h.startswith("IN;SP1;")
    assert "PD400,0,400,400,0,400,0,0" in h
    assert h.endswith("PU0,0;SP0;")


def test_speed_only_when_set():
    assert "VS" not in plotcore.to_hpgl([square(10)], overcut_mm=0)
    h = plotcore.to_hpgl([square(10)], overcut_mm=0, speed_cm_s=20)
    assert h.startswith("IN;SP1;VS20;PU")


def test_step_size_0_01():
    h = plotcore.to_hpgl([square(10)], step_mm=0.01, overcut_mm=0)
    assert "PD1000,0" in h


def test_overcut_extends_closed_contour():
    h = plotcore.to_hpgl([square(10)], step_mm=0.025, overcut_mm=1)
    assert h.split("PD")[1].split(";")[0].endswith("0,0,40,0")


def test_inner_before_outer():
    outer = square(50)
    inner = square(5, 10, 10)
    h = plotcore.to_hpgl([outer, inner], overcut_mm=0)
    assert h.index("PU400,400") < h.index("PU0,0;PD")


def test_hpgl_roundtrip(tmp_path):
    polys = [square(10), square(5, 20, 20)]
    f = tmp_path / "x.hpgl"
    f.write_text(plotcore.to_hpgl(polys, overcut_mm=0))
    back, warnings = plotcore.load_hpgl(str(f))
    assert len(back) == 2
    assert plotcore.bbox(back) == pytest.approx((0, 0, 25, 25))
    assert warnings == []


def test_cut_length():
    assert plotcore.cut_length_mm([square(10)]) == pytest.approx(40)


def test_svg_arcs_and_ellipse(tmp_path):
    f = tmp_path / "arc.svg"
    f.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="50mm" viewBox="0 0 50 50">'
        '<path d="M5 25 A20 10 0 0 1 45 25 Q25 50 5 25 Z"/>'
        '<ellipse cx="25" cy="25" rx="10" ry="5"/></svg>'
    )
    polys, _ = plotcore.load_svg(str(f))
    assert len(polys) == 2
    assert all(closed for _, closed in polys)
    _, _, x1, y1 = plotcore.bbox(polys)
    assert y1 == pytest.approx(40, abs=0.01)  # Breite 5..45 mm -> 40 mm quer


# --- Druckerwarteschlange -------------------------------------------------- #


def test_status_bits_match_winspool():
    win32print = pytest.importorskip("win32print")
    for name, value in vars(plotcore).items():
        if name.startswith(("JOB_STATUS_", "PRINTER_STATUS_", "PRINTER_ATTRIBUTE_")):
            assert getattr(win32print, name) == value, name


def test_printer_problem():
    assert plotcore.printer_problem(0, 0) is None
    assert plotcore.printer_problem(plotcore.PRINTER_STATUS_ERROR, 0) == "Fehler"
    assert plotcore.printer_problem(0, plotcore.PRINTER_ATTRIBUTE_WORK_OFFLINE) == "offline"
    both = plotcore.PRINTER_STATUS_PAUSED | plotcore.PRINTER_STATUS_PAPER_OUT
    assert plotcore.printer_problem(both, 0) == "angehalten, kein Material"


def test_job_problem():
    job = plotcore.QueueJob(7, "SchneidPlot", plotcore.JOB_STATUS_PRINTING)
    assert job.problem is None and not job.done
    job = plotcore.QueueJob(7, "SchneidPlot", plotcore.JOB_STATUS_ERROR | plotcore.JOB_STATUS_PRINTING)
    assert job.problem == "Fehler"
    assert plotcore.QueueJob(7, "x", 0, "Gerät antwortet nicht").problem == "Gerät antwortet nicht"
    assert plotcore.QueueJob(7, "x", plotcore.JOB_STATUS_PRINTED).done


def test_queue_warnings_empty():
    assert plotcore.QueueState(None, []).warnings() == []


def test_queue_warnings_blocked_queue():
    """Der Fall vom Dezember 2026: ein Auftrag mit Fehler, dahinter wartende."""
    jobs = [
        plotcore.QueueJob(7, "SchneidPlot", plotcore.JOB_STATUS_ERROR | plotcore.JOB_STATUS_PRINTING),
        plotcore.QueueJob(8, "SchneidPlot", 0),
    ]
    text = "\n".join(plotcore.QueueState("Fehler", jobs).warnings())
    assert "Der Drucker meldet: Fehler" in text
    assert "2 ältere Aufträge" in text
    assert "Nr. 7" in text and "blockiert" in text


def test_queue_warnings_ignore_own_job():
    jobs = [plotcore.QueueJob(9, "SchneidPlot", 0)]
    assert plotcore.QueueState(None, jobs).warnings(ignore_job=9) == []
    assert plotcore.QueueState(None, jobs).job(9) is jobs[0]
    assert plotcore.QueueState(None, jobs).job(10) is None


def test_queue_state_without_windows(monkeypatch):
    monkeypatch.setattr(plotcore.sys, "platform", "linux")
    assert plotcore.queue_state("MIMAKI CG-60SR") is None
