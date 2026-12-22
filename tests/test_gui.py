"""GUI-Tests der Grundfunktionen (Motive, Anordnen, Plotten in Datei)."""

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QFileDialog

from schneidplot import plotcore


def rect_poly(w, h):
    """w = Ausdehnung in X (Vorschub), h = in Y (quer)."""
    return [([(0, 0), (w, 0), (w, h), (0, h), (0, 0)], True)]


def rect_of(item):
    r = item.rect_mm()
    return pytest.approx((r.left(), r.top(), r.right(), r.bottom()), abs=1e-6)


def test_add_places_side_by_side(window):
    a = window.add_job("a", rect_poly(10, 20))
    b = window.add_job("b", rect_poly(10, 20))
    assert (0, 0, 10, 20) == rect_of(a)
    assert (0, 25, 10, 45) == rect_of(b)
    assert window.job_list.count() == 2


def test_rotate_mirror_scale(window):
    a = window.add_job("a", [([(0, 0), (10, 0), (0, 20), (0, 0)], True)])
    a.setSelected(True)
    window.rotate_selected()
    assert a.size_mm() == pytest.approx((20, 10))
    window.in_w.setValue(30)  # Breite = Y-Ausdehnung, proportional
    assert a.size_mm() == pytest.approx((60, 30))
    window.rotate_selected()
    window.rotate_selected()
    window.rotate_selected()
    pts = a.plot_polylines()[0][0]
    assert pts[1] == pytest.approx((30, 0), abs=1e-6)
    window.mirror_selected()
    pts = a.plot_polylines()[0][0]
    assert pts[0] == pytest.approx((0, 60), abs=1e-6)
    assert a.pos() == QPointF(0, 0)


def test_duplicate_and_remove(window):
    a = window.add_job("a", rect_poly(10, 20))
    a.setSelected(True)
    window.rotate_selected()
    window.duplicate_selected()
    assert len(window.jobs()) == 2
    (b,) = window.selected_jobs()
    assert b is not a and b.name == "a"
    assert b.size_mm() == pytest.approx(a.size_mm())
    assert b.pos().y() == pytest.approx(15)
    window.remove_selected()
    assert window.jobs() == [a]
    assert window.job_list.count() == 1


def test_arrange_and_outside(window):
    window.mat_w.setValue(100)
    window.mat_h.setValue(50)
    items = [window.add_job(str(i), rect_poly(10, 20)) for i in range(3)]
    assert items[2].is_outside()
    window.arrange()
    assert not any(i.is_outside() for i in items)
    assert "außerhalb" not in window.info.text()


def test_list_and_scene_selection(window):
    a = window.add_job("a", rect_poly(10, 20))
    window.add_job("b", rect_poly(10, 20))
    a.setSelected(True)
    assert window.job_list.item(0).isSelected() and not window.job_list.item(1).isSelected()
    window.job_list.item(1).setSelected(True)
    assert len(window.selected_jobs()) == 2


def test_plot_to_file_with_weed_frame(window, tmp_path, monkeypatch):
    target = tmp_path / "out.hpgl"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    a = window.add_job("a", rect_poly(10, 20))
    a.setPos(10, 10)
    window.weed.setChecked(True)
    window.weed_margin.setValue(5)
    window.overcut.setValue(0)
    window.plot(force_file=True)
    polys, _ = plotcore.load_hpgl(str(target))
    assert len(polys) == 2
    assert plotcore.bbox(polys) == pytest.approx((0, 0, 20, 30))


@pytest.mark.parametrize(("speed", "expected"), [(0, None), (20, "VS20;")])
def test_plot_speed(window, tmp_path, monkeypatch, speed, expected):
    target = tmp_path / "out.hpgl"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    window.add_job("a", rect_poly(10, 20)).setPos(10, 10)
    window.speed.setValue(speed)
    assert window.speed.text() == ("vom Gerät" if speed == 0 else "20 cm/s")
    window.plot(force_file=True)
    h = target.read_text()
    if expected:
        assert expected in h
    else:
        assert "VS" not in h
    assert window.project().cutting.speed_cm_s == speed


def test_plot_nothing(window, dialogs):
    window.plot(force_file=True)
    assert dialogs.texts == ["Nichts zu schneiden."]


def test_plot_negative_refused(window, dialogs):
    window.add_job("a", rect_poly(10, 20)).setPos(-5, 0)
    window.plot(force_file=True)
    assert "negative Koordinaten" in dialogs.texts[0]
