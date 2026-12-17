"""GUI-Tests für „Als Textpfad verwenden“."""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QTransform
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from schneidplot.gui.curve_editor import StartHandle
from schneidplot.gui.text_item import TextItem
from schneidplot.text.geometry import circle
from schneidplot.text.spec import PathArrangement


def ring(radius, center=(0, 0)):
    pts = [(x + center[0], y + center[1]) for x, y in circle(radius)]
    return pts + pts[:1], True


@pytest.fixture
def motif(window):
    """Außenkreis und zwei kleine Kreise, einer davon am Rand."""
    window.settings.setValue("text_family", "Fira Sans")
    job = window.add_job("logo", [ring(50, (50, 50)), ring(10, (50, 50)), ring(5, (110, 50))])
    job.setPos(100, 120)
    window.view.setTransform(QTransform(0, -3, -3, 0, 0, 0))
    window.view.centerOn(150, 170)
    return job


def scene_points(item):
    return [item.mapToScene(QPointF(*p)) for pts, _ in item.layout.guides for p in pts]


def box(points):
    xs, ys = [p.x() for p in points], [p.y() for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def test_single_contour_becomes_guide(window):
    job = window.add_job("kreis", [ring(50, (50, 50))])
    job.setPos(100, 120)
    item = window.use_as_text_path(job, 0)
    assert window.jobs() == [item]
    assert window.selected_jobs() == [item]
    assert box(scene_points(item)) == pytest.approx((100, 120, 200, 220), abs=0.01)
    a = item.spec.arrangement
    assert a.closed and item.spec.align == "center"
    letters = item.mapToScene(item.local_rect()).boundingRect()
    assert letters.center().y() == pytest.approx(170, abs=5)  # oben, T ist breiter als t
    assert letters.left() > 180


@pytest.mark.parametrize("change", ["none", "rotate", "mirror", "scale"])
def test_contour_moves_out_of_motif(window, motif, change):
    if change == "rotate":
        window.rotate_selected() or motif.setSelected(True)
        window.rotate_selected()
    elif change == "mirror":
        motif.setSelected(True)
        window.mirror_selected()
    elif change == "scale":
        motif.scale_x = motif.scale_y = 1.5
        motif.apply_transform()
    before = motif.plot_polylines()
    item = window.use_as_text_path(motif, 2)  # bestimmt den Rand des Motivs mit
    assert len(motif.polylines) == 2
    for (a, _), (b, _) in zip(before[:2], motif.plot_polylines(), strict=True):
        for p, q in zip(a, b, strict=True):
            assert p == pytest.approx(q, abs=0.01)  # der Rest bleibt genau liegen
    want = [QPointF(*p) for p in before[2][0]]
    assert box(scene_points(item)) == pytest.approx(box(want), abs=0.01)
    assert not item.mirrored


def test_open_path_runs_left_to_right(window):
    # auf dem Bildschirm rechts = kleines Y, gezeichnet von rechts nach links
    job = window.add_job("linie", [([(0, 0), (10, 50), (0, 100)], False)])
    item = window.use_as_text_path(job, 0)
    a = item.spec.arrangement
    assert not a.closed and a.points[0] == (0, 0) and a.points[-1][0] == pytest.approx(100)
    assert window.curve_editor is None
    assert not window.text_panel.draw_btn.isVisibleTo(window.text_panel)


def test_too_short_contour(window, dialogs):
    job = window.add_job("punkt", [([(0, 0), (0.1, 0)], False)])
    assert window.use_as_text_path(job, 0) is None
    assert window.jobs() == [job]
    assert "zu kurz" in dialogs.texts[-1]


def test_context_menu_picks_nearest_contour(window, motif):
    seen = []

    def choose():
        menu = QApplication.activePopupWidget()
        if menu is None:
            return
        seen.append((menu.actions()[0].text(), window.view.highlight))
        window.view.grab()
        menu.actions()[0].trigger()
        menu.close()

    def right_click(pos):
        vp = window.view.viewport()
        QTimer.singleShot(50, choose)
        QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Mouse, pos, vp.mapToGlobal(pos)))
        QTest.qWait(100)

    x, y = motif.plot_polylines()[1][0][0]  # auf dem inneren Kreis
    right_click(window.view.mapFromScene(x, y))
    assert "Markierte Kontur" in seen[0][0]
    assert seen[0][1] is not None and window.view.highlight is None
    (item,) = [j for j in window.jobs() if isinstance(j, TextItem)]
    x0, y0, x1, y1 = box(scene_points(item))
    assert (x1 - x0, y1 - y0) == pytest.approx((20, 20), abs=0.05)

    seen.clear()
    right_click(QPoint(1, 1))  # leere Fläche: kein Menü
    assert seen == []


def test_drag_start_point(window, motif):
    item = window.use_as_text_path(motif, 0)
    handle = window.curve_editor
    assert isinstance(handle, StartHandle)
    vp = window.view.viewport()
    start = window.view.mapFromScene(handle.position())
    right = window.view.mapFromScene(150, 120)  # rechts außen am Kreis
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
    from test_gui_curve import mouse_move

    for i in range(1, 5):
        mouse_move(vp, start + (right - start) * i / 4, Qt.NoModifier)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, right)
    assert window.selected_jobs() == [item]
    p = handle.position()
    assert (p.x(), p.y()) == pytest.approx((150, 120), abs=1)
    assert window.text_panel.start.value() == pytest.approx(item.spec.arrangement.start_mm, abs=0.06)
    letters = item.mapToScene(item.local_rect()).boundingRect()
    assert letters.center().x() == pytest.approx(150, abs=5)
    assert letters.top() < 115
    assert box(scene_points(item)) == pytest.approx((100, 120, 200, 220), abs=0.01)  # Pfad bleibt liegen


def test_side_switch_moves_start(window, motif):
    item = window.use_as_text_path(motif, 0)
    p = window.text_panel
    assert p.curve_side.itemText(0) == "Außen"
    p.curve_side.setCurrentIndex(1)
    p.flush()
    q = window.curve_editor.position()
    assert (q.x(), q.y()) == pytest.approx((100, 170), abs=0.2)  # unten, dort ist er lesbar
    assert item.spec.arrangement.side == "right"


def test_switch_arrangement_and_back(window, motif):
    item = window.use_as_text_path(motif, 0)
    p = window.text_panel
    before = item.spec.arrangement
    index = p.arrangement.findData("path")
    for kind in ("straight", "bezier"):
        p.arrangement.setCurrentIndex(p.arrangement.findData(kind))
        p.flush()
        assert not isinstance(item.spec.arrangement, PathArrangement)
    assert item.spec.arrangement.start_mm == 0  # Startpunkt gehört zum Pfad, nicht zur Kurve
    p.arrangement.setCurrentIndex(index)
    p.flush()
    assert item.spec.arrangement.points == before.points
    assert item.spec.arrangement.start_mm == pytest.approx(before.start_mm, abs=0.06)

    window.create_text(QPointF(20, 300))  # neues Feld kennt den Pfad nicht
    assert not p.arrangement.model().item(index).isEnabled()


def test_project_roundtrip(window, motif, tmp_path, dialogs):
    window.use_as_text_path(motif, 0)
    path = tmp_path / "p.schneidplot"
    assert window._save_to(str(path))
    before = [j.plot_polylines() for j in window.jobs()]
    window.open_project(str(path))
    after = [j.plot_polylines() for j in window.jobs()]
    assert sorted(map(str, before)) == sorted(map(str, after))
    assert not window.is_dirty()
