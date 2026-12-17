"""GUI-Tests für das Zeichnen und Bearbeiten von Kurven."""

import math

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from schneidplot.text.spec import BezierArrangement


@pytest.fixture
def curve(window):
    """Textfeld auf der Standardkurve, gut sichtbar mitten auf dem Material."""
    window.settings.setValue("text_family", "Fira Sans")
    item = window.create_text(QPointF(300, 400))
    p = window.text_panel
    p.arrangement.setCurrentIndex(p.arrangement.findData("bezier"))
    p.flush()
    window.view.setTransform(window.view.transform().fromScale(1, 1))
    window.view.setTransform(type(window.view.transform())(0, -3, -3, 0, 0, 0))
    window.view.centerOn(300, 350)
    window.view.setFocus()
    return item


def px(window, item, x, y):
    return window.view.mapFromScene(item.text_to_scene(x, y))


def drag(window, start, end, modifier=Qt.NoModifier):
    vp = window.view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, modifier, start)
    for i in range(1, 5):
        mouse_move(vp, start + (end - start) * i / 4, modifier)
    QTest.mouseRelease(vp, Qt.LeftButton, modifier, end)


def mouse_move(vp, pos, modifier, button=Qt.LeftButton):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    p = QPointF(pos)
    e = QMouseEvent(QEvent.MouseMove, p, vp.mapToGlobal(p), Qt.NoButton, button, modifier)
    QApplication.sendEvent(vp, e)


def nodes(item):
    return item.spec.arrangement.nodes


def test_default_curve_and_editor(window, curve):
    assert isinstance(curve.spec.arrangement, BezierArrangement)
    assert window.curve_editor is not None and window.curve_editor.item is curve
    a = curve.anchor_scene()
    assert (a.x(), a.y()) == pytest.approx((300, 400), abs=0.001)  # Anfang bleibt liegen
    window.view.grab()
    window.scene.clearSelection()
    assert window.curve_editor is None
    curve.setSelected(True)
    assert window.curve_editor is not None


def test_drag_node_keeps_selection(window, curve):
    last = nodes(curve)[-1]
    drag(window, px(window, curve, last.x, last.y), px(window, curve, last.x + 40, last.y - 20))
    moved = nodes(curve)[-1]
    assert (moved.x, moved.y) == pytest.approx((last.x + 40, last.y - 20), abs=1)
    assert (moved.in_dx, moved.in_dy) == (last.in_dx, last.in_dy)
    assert window.selected_jobs() == [curve]
    a = curve.anchor_scene()
    assert (a.x(), a.y()) == pytest.approx((300, 400), abs=0.01)


def test_drag_on_mirrored_and_rotated_text(window, curve):
    window.mirror_selected()
    window.rotate_selected()
    window.view.centerOn(curve.rect_mm().center())
    last = nodes(curve)[-1]
    target = px(window, curve, last.x, last.y) + QPointF(30, 12).toPoint()
    drag(window, px(window, curve, last.x, last.y), target)
    moved = nodes(curve)[-1]
    assert (px(window, curve, moved.x, moved.y) - target).manhattanLength() <= 2


def test_double_click_inserts_and_delete_removes(window, curve):
    count = len(nodes(curve))
    from schneidplot.text import curves

    x, y = curves.point(curves.controls(*nodes(curve)), 0.5)
    QTest.mouseDClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, px(window, curve, x, y))
    assert len(nodes(curve)) == count + 1
    assert window.curve_editor.selected == 1
    QTest.keyClick(window.view, Qt.Key_Delete)
    assert len(nodes(curve)) == count
    assert window.jobs() == [curve]  # nur der Knoten, nicht das Feld
    QTest.keyClick(window.view, Qt.Key_Delete)
    assert window.jobs() == []
    assert window.curve_editor is None


def test_alt_drag_breaks_corner(window, curve):
    from schneidplot.text import curves

    x, y = curves.point(curves.controls(*nodes(curve)), 0.5)
    QTest.mouseDClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, px(window, curve, x, y))
    n = nodes(curve)[1]
    start = px(window, curve, n.x + n.out_dx, n.y + n.out_dy)
    end = px(window, curve, n.x + n.out_dx, n.y + n.out_dy + 20)
    drag(window, start, end, Qt.AltModifier)
    b = nodes(curve)[1]
    assert b.corner
    assert (b.in_dx, b.in_dy) == pytest.approx((n.in_dx, n.in_dy))
    assert b.out_dy == pytest.approx(n.out_dy + 20, abs=1)


def test_draw_new_curve(window, curve):
    window.text_panel.draw_btn.click()
    vp = window.view.viewport()
    a, b, c = (window.view.mapFromScene(*p) for p in ((250, 450), (320, 380), (250, 300)))
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, a)
    drag(window, b, b + (c - a) / 4)
    mouse_move(vp, c, Qt.NoModifier, Qt.NoButton)
    window.view.grab()
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, c)
    QTest.keyClick(window.view, Qt.Key_Return)
    assert window.view.drawing is None
    n = nodes(curve)
    assert len(n) == 3
    assert (n[0].x, n[0].y) == (0, 0) and n[0].corner
    assert not n[1].corner and math.hypot(n[1].out_dx, n[1].out_dy) > 5
    for node, p in zip(n, (a, b, c), strict=True):
        assert (px(window, curve, node.x, node.y) - p).manhattanLength() <= 2


def test_cancel_drawing_keeps_curve(window, curve):
    before = nodes(curve)
    window.text_panel.draw_btn.click()
    QTest.mouseClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, window.view.rect().center())
    QTest.keyClick(window.view, Qt.Key_Escape)
    assert nodes(curve) == before


def test_panel_values_and_switching(window, curve):
    p = window.text_panel
    assert p.start.isVisibleTo(p) and p.align.isVisibleTo(p) and not p.radius.isVisibleTo(p)
    p.start.setValue(5)
    p.curve_side.setCurrentIndex(1)
    p.flush()
    assert (curve.spec.arrangement.start_mm, curve.spec.arrangement.side) == (5, "right")
    before = nodes(curve)
    p.arrangement.setCurrentIndex(0)
    p.flush()
    assert window.curve_editor is None
    p.arrangement.setCurrentIndex(p.arrangement.findData("bezier"))
    p.flush()
    assert nodes(curve) == before


def test_project_roundtrip_with_pending_drag(window, curve, tmp_path, monkeypatch):
    from schneidplot.text import curves

    out = tmp_path / "x.hpgl"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    window.curve_editor.set_nodes(curves.move_node(nodes(curve), 1, 120, 10))  # noch nicht übernommen
    path = tmp_path / "p.schneidplot"
    assert window._save_to(str(path))
    assert nodes(curve)[1].x == 120
    window.plot(force_file=True)
    before = out.read_text()
    window.open_project(str(path))
    window.plot(force_file=True)
    assert out.read_text() == before
