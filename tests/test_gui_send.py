"""Senden an den Drucker: Prüfung der Warteschlange, Wächter, sichtbare Fehler."""

import sys

import pytest
from PySide6.QtWidgets import QMessageBox

from schneidplot import plotcore
from schneidplot.gui import errors, send_watch
from schneidplot.gui.send_watch import SendWatch

PRINTER = "MIMAKI CG-60SR"
ERROR = plotcore.JOB_STATUS_ERROR | plotcore.JOB_STATUS_PRINTING


def rect_poly(w, h):
    return [([(0, 0), (w, 0), (w, h), (0, h), (0, 0)], True)]


@pytest.fixture
def plotter(window, monkeypatch):
    """Ein Motiv auf dem Material, ein Drucker 'MIMAKI CG-60SR', Senden wird aufgezeichnet."""
    window.add_job("a", rect_poly(10, 20)).setPos(10, 10)
    window.printer.insertItem(0, PRINTER)
    window.printer.setCurrentText(PRINTER)
    sent = []

    def fake_send(printer, data):
        sent.append((printer, data))
        return plotcore.Sent(len(data), 12)

    monkeypatch.setattr(plotcore, "send_raw", fake_send)
    monkeypatch.setattr(plotcore, "queue_state", lambda printer: plotcore.QueueState(None, []))
    return sent


def test_send_starts_watch(window, plotter, dialogs):
    window.plot()
    assert len(plotter) == 1
    assert not dialogs.texts[0].startswith("ACHTUNG")
    assert "Auftrag Nr. 12" in window.statusBar().currentMessage()
    assert window.send_watch is not None and window.send_watch.job_id == 12
    window.send_watch.stop()


def test_blocked_queue_warns_before_sending(window, plotter, dialogs, monkeypatch):
    jobs = [plotcore.QueueJob(7, "SchneidPlot", ERROR), plotcore.QueueJob(8, "SchneidPlot", 0)]
    monkeypatch.setattr(plotcore, "queue_state", lambda printer: plotcore.QueueState("Fehler", jobs))
    dialogs.answer = QMessageBox.No
    window.plot()
    assert plotter == []
    text = dialogs.texts[0]
    assert text.startswith("ACHTUNG")
    assert "Nr. 7" in text and "blockiert" in text and "Fehler" in text


def test_queue_query_failure_does_not_block_sending(window, plotter, dialogs, monkeypatch):
    def broken(printer):
        raise OSError("Zugriff verweigert")

    monkeypatch.setattr(plotcore, "queue_state", broken)
    window.plot()
    assert len(plotter) == 1
    window.send_watch.stop()


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def watch_with(states, clock=None):
    """Wächter, dessen Abfrage nacheinander 'states' liefert."""
    states = list(states)
    w = SendWatch(PRINTER, 12, query=lambda printer: states.pop(0), clock=clock or Clock())
    log = {"message": [], "failed": [], "finished": 0}
    w.message.connect(log["message"].append)
    w.failed.connect(log["failed"].append)
    w.finished.connect(lambda: log.__setitem__("finished", log["finished"] + 1))
    w.start()
    return w, log


def test_watch_reports_transfer(window):
    w, log = watch_with(
        [
            plotcore.QueueState(None, [plotcore.QueueJob(12, "SchneidPlot", plotcore.JOB_STATUS_PRINTING)]),
            plotcore.QueueState(None, []),
        ]
    )
    w.check()
    assert w.timer.isActive() and "wird an" in log["message"][-1]
    w.check()
    assert not w.timer.isActive() and log["finished"] == 1
    assert "übertragen" in log["message"][-1] and log["failed"] == []


def test_watch_reports_error_once(window):
    w, log = watch_with([plotcore.QueueState(None, [plotcore.QueueJob(12, "SchneidPlot", ERROR)])])
    w.check()
    assert not w.timer.isActive()
    assert len(log["failed"]) == 1
    assert "nimmt Auftrag Nr. 12 nicht an" in log["failed"][0] and "REMOTE" in log["failed"][0]


def test_watch_counts_jobs_ahead(window):
    jobs = [plotcore.QueueJob(11, "alt", 0), plotcore.QueueJob(12, "SchneidPlot", 0)]
    w, log = watch_with([plotcore.QueueState(None, jobs)])
    w.check()
    assert "1 Auftrag davor" in log["message"][-1]
    w.stop()


def test_watch_gives_up_after_timeout(window):
    clock = Clock()
    job = [plotcore.QueueJob(12, "SchneidPlot", plotcore.JOB_STATUS_PRINTING)]
    w, log = watch_with([plotcore.QueueState(None, job)] * 2, clock)
    w.check()
    assert w.timer.isActive()
    clock.now = send_watch.TIMEOUT_S + 1
    w.check()
    assert not w.timer.isActive() and "liegt noch" in log["message"][-1] and log["failed"] == []


def test_watch_stops_when_query_unavailable(window):
    w, log = watch_with([None])
    w.check()
    assert not w.timer.isActive() and log["failed"] == []


# --- Unerwartete Fehler ---------------------------------------------------- #


def test_write_log(tmp_path):
    path = tmp_path / "sub" / "fehler.log"
    assert errors.write_log("Traceback: kaputt", path) == path
    errors.write_log("zweiter", path)
    text = path.read_text(encoding="utf-8")
    assert "kaputt" in text and "zweiter" in text and "SchneidPlot" in text


def test_excepthook_logs_and_shows(tmp_path, monkeypatch):
    path = tmp_path / "fehler.log"
    monkeypatch.setattr(errors, "log_path", lambda: path)
    shown = []
    monkeypatch.setattr(errors, "show_error", lambda text, p: shown.append((text, p)))
    monkeypatch.setattr(sys, "stderr", None)  # wie im Bundle ohne Konsole
    try:
        raise ValueError("cannot convert float NaN to integer")
    except ValueError:
        errors.excepthook(*sys.exc_info())
    assert "NaN" in path.read_text(encoding="utf-8")
    assert len(shown) == 1 and shown[0][1] == path and "ValueError" in shown[0][0]


def test_show_error_dialog(window, monkeypatch):
    texts = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: texts.append(box.text()))
    errors.show_error("Traceback …\nValueError: kaputt", None)
    assert texts and "ValueError: kaputt" in texts[0]
