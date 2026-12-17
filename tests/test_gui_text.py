"""GUI-Tests für Textfelder und Projekte."""

import gc
import json
import threading
import time
from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from schneidplot import plotcore
from schneidplot.gui.font_dialog import FontDialog, FontModel
from schneidplot.text.fonts import FontIndex
from schneidplot.text.spec import ArcArrangement, FontRef, StampArrangement

SQUARE = [([(0, 0), (10, 0), (10, 20), (0, 20), (0, 0)], True)]


@pytest.fixture
def text(window):
    window.settings.setValue("text_family", "Fira Sans")
    return window.create_text(QPointF(100, 300))


@pytest.fixture
def save_path(tmp_path, monkeypatch):
    path = tmp_path / "datei.out"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    return path


def type_text(window, value):
    window.text_panel.text.setPlainText(value)
    window.text_panel.flush()


def export(window, path):
    window.plot(force_file=True)
    return path.read_text(encoding="ascii")


# --- Textfeld ------------------------------------------------------------- #


def test_text_tool_click(window):
    window.settings.setValue("text_family", "Fira Sans")
    QTest.keyClick(window.view, Qt.Key_T)
    assert window.text_action.isChecked()
    QTest.mouseClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, window.view.mapFromScene(50, 400))
    (item,) = window.text_items()
    assert item.anchor_scene().x() == pytest.approx(50, abs=1)
    assert item.anchor_scene().y() == pytest.approx(400, abs=1)
    assert window.select_action.isChecked()
    assert window.text_scroll.isVisible() and not window.sel_box.isVisible()
    # Panel hat den Fokus, „Text“ ist markiert: einfach lostippen, auch mit T
    assert window.focusWidget() is window.text_panel.text
    QTest.keyClicks(window.text_panel.text, "Tor")
    QTest.qWait(250)  # Entprellung
    assert item.spec.text == "Tor"
    assert window.job_list.item(0).text() == "Tor"


def test_anchor_stays_while_typing(window, text):
    for value in ("Raum", "Raum 1.07", "Raum\ngj", "", "X"):
        type_text(window, value)
        p = text.anchor_scene()
        assert (p.x(), p.y()) == pytest.approx((100, 300), abs=0.001)
    # linksbündig: Text läuft vom Anker nach rechts (= kleineres Y)
    assert text.rect_mm().bottom() == pytest.approx(300, abs=0.01)


def test_leading_spaces_move_text_right(window, text):
    type_text(window, "Raum")
    left = text.rect_mm().bottom()
    type_text(window, "    Raum")
    assert text.rect_mm().bottom() < left - 5  # rechts = kleineres Y
    p = text.anchor_scene()
    assert (p.x(), p.y()) == pytest.approx((100, 300), abs=0.001)
    type_text(window, "Raum")
    assert text.rect_mm().bottom() == pytest.approx(left, abs=0.001)


def test_anchor_stays_with_snap_and_rotation(window, text):
    window.snap.setChecked(True)
    window.rotate_selected()
    before = text.anchor_scene()
    type_text(window, "länger")
    after = text.anchor_scene()
    assert (after.x(), after.y()) == pytest.approx((before.x(), before.y()), abs=0.001)


def test_double_click_edits(window, text):
    window.scene.clearSelection()
    assert not window.text_scroll.isVisible()
    window.view.setFocus()
    center = window.view.mapFromScene(text.rect_mm().center())
    QTest.mouseDClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier, center)
    assert window.selected_jobs() == [text]
    assert window.focusWidget() is window.text_panel.text


def test_panel_controls(window, text):
    p = window.text_panel
    p.cap.setValue(50)
    p.flush()
    assert text.spec.cap_height_mm == 50
    p.style.setCurrentText("Bold")
    p.flush()
    assert text.spec.font == FontRef("Fira Sans", "Bold", "FiraSans-Bold.ttf")
    p.fit.setChecked(True)
    p.fit_width.setValue(120)
    p.flush()
    assert text.size_mm()[1] == pytest.approx(120, abs=0.05)
    assert "Versalhöhe" in p.cap_result.text()
    p.pos_x.setValue(12)
    assert text.pos().x() == 12
    p.set_family("Pacifico")
    assert text.spec.font.family == "Pacifico"
    assert p.bold.isVisibleTo(p) and p.italic.isVisibleTo(p)  # kein echter Schnitt vorhanden
    p.bold.setChecked(True)
    p.flush()
    assert text.spec.synthetic_bold
    p.set_family("Fira Sans")
    assert not text.spec.synthetic_bold  # jetzt gibt es einen echten
    assert not p.bold.isVisibleTo(p)


def test_pending_edit_goes_to_the_right_item(window, text):
    other = window.create_text(QPointF(50, 300))
    window.text_panel.text.setPlainText("zwei")  # noch nicht übernommen
    window.scene.clearSelection()
    text.setSelected(True)
    assert other.spec.text == "zwei"
    assert text.spec.text == "Text"
    assert window.text_panel.text.toPlainText() == "Text"


def test_duplicate_keeps_text_editable(window, text):
    window.mirror_selected()
    window.duplicate_selected()
    (copy,) = window.selected_jobs()
    assert copy is not text and copy.mirrored
    type_text(window, "Kopie")
    assert (text.spec.text, copy.spec.text) == ("Text", "Kopie")


def test_plot_text(window, text, save_path):
    window.overcut.setValue(0)
    type_text(window, "H")
    window.text_panel.frame.setChecked(True)
    window.text_panel.flush()
    export(window, save_path)
    polys, _ = plotcore.load_hpgl(str(save_path))
    assert len(polys) == 2
    x0, _, x1, _ = plotcore.bbox(polys[:1])  # innen vor außen: erst das H
    assert x1 - x0 == pytest.approx(30, abs=0.05)


def test_plot_takes_pending_input(window, text, save_path):
    window.text_panel.text.setPlainText("HHH")
    export(window, save_path)
    assert len(plotcore.load_hpgl(str(save_path))[0]) == 3


def test_empty_text(window, text, save_path, dialogs):
    type_text(window, "")
    window.weed.setChecked(True)
    assert window.weed_frame_rect() is None
    window.view.grab()
    window.plot(force_file=True)
    assert dialogs.texts == ["Nichts zu schneiden."]
    assert not save_path.exists()


def test_mirrored_asks_before_plotting(window, text, save_path, dialogs):
    window.text_panel.mirror.setChecked(True)
    assert text.mirrored
    window.view.grab()  # Kennzeichnung zeichnen
    dialogs.answer = QMessageBox.No
    window.plot(force_file=True)
    assert "SPIEGELSCHRIFT" in dialogs.texts[-1]
    assert not save_path.exists()
    dialogs.answer = QMessageBox.Yes
    window.plot(force_file=True)
    assert save_path.exists()


def test_warnings_shown(window, text):
    window.text_panel.cap.setValue(3)
    window.text_panel.flush()
    assert "Versalhöhe" in window.text_panel.hints.text()
    window.settings.setValue("min_cap_height", 1)
    window.settings.setValue("min_stroke", 0)
    window.refresh_texts()
    assert window.text_panel.hints.text() == ""


# --- Projekt -------------------------------------------------------------- #


def test_project_roundtrip(window, text, tmp_path, save_path, dialogs):
    type_text(window, "Größe\nÄ 1")
    window.rotate_selected()
    window.mirror_selected()
    window.segment.setValue(0.3)
    window.add_job("quadrat", SQUARE).setPos(3.3, 7.7)
    before = export(window, save_path)
    path = tmp_path / "p.schneidplot"
    assert window._save_to(str(path))
    window.new_project()
    assert window.jobs() == []
    window.segment.setValue(1)
    window.snap.setChecked(True)  # darf die Lage beim Laden nicht verändern
    window.open_paths([str(path)])
    assert window.segment.value() == 0.3
    assert export(window, save_path) == before
    assert not window.is_dirty()


def test_missing_font(window, text, tmp_path, dialogs, save_path):
    path = tmp_path / "p.schneidplot"
    text.set_spec(replace(text.spec, font=FontRef("Gibt es nicht", "Schwarz")))
    window.on_text_changed(text)
    window._save_to(str(path))
    dialogs.texts.clear()
    window.open_project(str(path))
    assert any("Gibt es nicht Schwarz" in t for t in dialogs.texts)
    (item,) = window.text_items()
    assert item.font_missing and item.polylines
    window.view.grab()
    # Verweis bleibt auch nach Änderungen und erneutem Speichern erhalten
    item.setSelected(True)
    type_text(window, "Neu")
    window.save()
    assert (
        json.loads(path.read_text(encoding="utf-8"))["items"][0]["spec"]["font"]["family"] == "Gibt es nicht"
    )
    dialogs.answer = QMessageBox.No
    window.plot(force_file=True)
    assert "Ersatzschrift" in dialogs.texts[-1]
    assert not save_path.exists()
    dialogs.answer = QMessageBox.Yes


def test_title_and_discard(window, dialogs, tmp_path, save_path):
    assert not window.is_dirty() and "*" not in window.windowTitle()
    job = window.add_job("a", SQUARE)
    assert window.windowTitle().startswith("*Unbenannt")

    dialogs.answer = QMessageBox.Cancel
    window.new_project()
    assert window.jobs() == [job]
    assert not window.close()

    dialogs.answer = QMessageBox.Save
    assert window.confirm_discard()
    saved = save_path.with_name(save_path.name + ".schneidplot")
    assert saved.exists()
    assert window.windowTitle().startswith(saved.name)

    job.setPos(20, 20)
    assert window.windowTitle().startswith("*")
    window.overcut.setValue(3)
    dialogs.answer = QMessageBox.Discard
    window.open_project(str(saved))
    assert window.overcut.value() == 1
    assert window.jobs()[0].pos() != QPointF(20, 20)

    window._fill_recent_menu()
    assert [a.text() for a in window.recent_menu.actions()] == [saved.name]


def test_broken_project_keeps_current(window, dialogs, tmp_path):
    path = tmp_path / "kaputt.schneidplot"
    path.write_text("{", encoding="utf-8")
    job = window.add_job("a", SQUARE)
    dialogs.answer = QMessageBox.Discard
    window.open_project(str(path))
    assert window.jobs() == [job]
    assert "beschädigt" in dialogs.texts[-1]


# --- Schriftdialog -------------------------------------------------------- #


def test_no_garbage_collection_during_font_scan(window, monkeypatch):
    """Im Schrift-Thread würde der Garbage Collector Qt-Objekte zerstören (Absturz)."""
    window.fonts()
    assert gc.isenabled()
    seen = []
    scan = FontIndex.scan

    def watched(index):
        seen.append((gc.isenabled(), threading.current_thread() is threading.main_thread()))
        scan(index)

    monkeypatch.setattr(FontIndex, "scan", watched)
    window._start_font_scan()
    # beendet sich von selbst, auch ohne dass jemand fonts() aufruft
    deadline = time.monotonic() + 20
    while window._font_thread is not None and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window._font_thread is None
    assert seen == [(False, False)]
    assert gc.isenabled()


def test_font_model(window):
    model = FontModel(window.fonts(), window.settings)
    assert model.rows == ["Fira Sans", "Pacifico"]
    model.toggle_favorite("Pacifico")
    assert model.rows == ["Pacifico", "Fira Sans"]
    assert FontModel(window.fonts(), window.settings).favorites == {"Pacifico"}  # gespeichert
    model.set_search("fir sa")
    assert model.rows == ["Fira Sans"]


def test_font_dialog(window):
    dialog = FontDialog(window.fonts(), window.settings, "Pacifico")
    dialog.show()
    for _ in range(5):
        QApplication.processEvents()
        QTest.qWait(20)
    assert len(dialog.view.itemDelegate()._cache) >= 2  # Vorschau mit eigenem Kern
    dialog.search.setText("fira")
    assert dialog.family() == "Fira Sans"
    dialog.accept()
    assert window.settings.value("font_recent") in ("Fira Sans", ["Fira Sans"])
    dialog.search.setText("gibt es nicht")
    assert dialog.family() == ""


# --- Kreis und Stempel ---------------------------------------------------- #


def choose(combo, value):
    combo.setCurrentIndex(combo.findData(value))


def test_switch_to_arc_and_stamp(window, text, save_path):
    p = window.text_panel
    center = text.rect_mm().center()
    choose(p.arrangement, "arc")
    p.flush()
    assert text.spec.arrangement == ArcArrangement()
    moved = text.rect_mm().center() - center
    assert (moved.x(), moved.y()) == pytest.approx((0, 0), abs=0.001)
    assert p.radius.isVisibleTo(p) and not p.align.isVisibleTo(p) and not p.bottom_text.isVisibleTo(p)

    choose(p.side, "inside")
    assert p.angle.value() == 180  # innen liest man unten
    p.flush()
    choose(p.arrangement, "stamp")
    p.bottom_text.setPlainText("unten")
    p.cut_guide.setChecked(True)
    p.offset.setValue(5)
    p.flush()
    assert text.spec.arrangement == StampArrangement(bottom_text="unten", offset_mm=5)
    assert window.job_list.item(0).text() == "Text / unten"
    assert p.gap_result.isVisibleTo(p)
    window.view.grab()
    count = len(text.polylines)
    p.pos_x.setValue(200)
    export(window, save_path)
    assert len(plotcore.load_hpgl(str(save_path))[0]) == count


def test_center_is_the_handle(window, text):
    p = window.text_panel
    choose(p.arrangement, "arc")
    p.flush()
    p.pos_x.setValue(200)
    p.pos_y.setValue(210)
    c = text.anchor_scene()
    assert (c.x(), c.y()) == pytest.approx((200, 210), abs=0.001)
    p.radius.setValue(70)
    p.flush()
    c = text.anchor_scene()
    assert (c.x(), c.y()) == pytest.approx((200, 210), abs=0.001)  # Mittelpunkt bleibt liegen
    assert not text.rect_mm().contains(c)
    assert window.scene.itemAt(c, window.view.transform()) is text  # trotzdem anfassbar

    window.snap.setChecked(True)
    text.setPos(text.pos() + QPointF(3, 4))
    c = text.anchor_scene()
    assert (c.x(), c.y()) == pytest.approx((200, 210), abs=0.001)  # rastet mit der Mitte ein


def test_arrangement_values_do_not_leak(window, text):
    p = window.text_panel
    choose(p.arrangement, "stamp")
    p.bottom_text.setPlainText("geheim")
    p.radius.setValue(99)
    p.flush()
    other = window.create_text(QPointF(50, 300))
    choose(p.arrangement, "stamp")
    p.flush()
    assert other.spec.arrangement == StampArrangement()


def test_round_project_roundtrip(window, text, tmp_path, save_path):
    p = window.text_panel
    choose(p.arrangement, "stamp")
    p.bottom_text.setPlainText("Ä\nb")
    p.flush()
    p.pos_x.setValue(200)
    before = export(window, save_path)
    path = tmp_path / "p.schneidplot"
    window._save_to(str(path))
    window.open_project(str(path))
    assert export(window, save_path) == before


def test_empty_round_text(window, text):
    choose(window.text_panel.arrangement, "arc")
    type_text(window, "")
    window.view.grab()
    assert text.polylines == []
    assert text.size_mm() == pytest.approx((100, 100), abs=0.05)
