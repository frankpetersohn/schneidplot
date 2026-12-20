"""
Beobachtet einen gesendeten Auftrag in der Windows-Warteschlange.

Der RAW-Druck meldet Erfolg, sobald die Daten in der Warteschlange liegen. Nimmt der
Plotter sie nicht an (aus, USB getrennt, nicht im REMOTE-Modus), bleibt der Auftrag mit
Fehler stehen. Im Hardwaretest dauerte das gut zwei Minuten. Deshalb fragt der Wächter
den Status eine Weile im Hintergrund ab und meldet einen Fehler einmal als Dialog.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from schneidplot import plotcore

INTERVAL_MS = 2000
TIMEOUT_S = 300

HINT = (
    "Bitte am Plotter prüfen:\n"
    "• eingeschaltet und per USB verbunden\n"
    "• Material eingelegt, Ursprung gesetzt, REMOTE-Modus\n"
    "• keine Meldung im Display\n\n"
    "Danach den Auftrag in der Windows-Druckwarteschlange neu starten oder löschen "
    "(Einstellungen › Drucker › Druckwarteschlange öffnen). Ein Auftrag mit Fehler "
    "hält alle späteren auf."
)


class SendWatch(QObject):
    """Fragt den Status von Auftrag 'job_id' ab, bis er fertig ist, Fehler meldet oder die Zeit abläuft."""

    message = Signal(str)  # für die Statusleiste
    failed = Signal(str)  # Text für einen Warndialog
    finished = Signal()

    def __init__(
        self,
        printer: str,
        job_id: int,
        parent: QObject | None = None,
        query: Callable[[str], plotcore.QueueState | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__(parent)
        self.printer = printer
        self.job_id = job_id
        self._query = query or plotcore.queue_state
        self._clock = clock
        self._start = clock()
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL_MS)
        self.timer.timeout.connect(self.check)

    def start(self) -> None:
        self.timer.start()

    def stop(self) -> None:
        if self.timer.isActive():
            self.timer.stop()
            self.finished.emit()

    def check(self) -> None:
        try:
            state = self._query(self.printer)
        except Exception:  # noqa: BLE001 – Abfrage ist nur ein Zusatz, Senden hat geklappt
            state = None
        if state is None:
            self.stop()
            return
        job = state.job(self.job_id)
        if job is None or job.done:
            self.message.emit(f"Auftrag Nr. {self.job_id} wurde an „{self.printer}“ übertragen.")
            self.stop()
            return
        problem = job.problem or state.printer_problem
        if problem:
            self.stop()
            self.message.emit(f"Auftrag Nr. {self.job_id}: {problem}")
            self.failed.emit(
                f"Der Plotter nimmt Auftrag Nr. {self.job_id} nicht an.\n"
                f"Status in der Warteschlange: {problem}.\n\n{HINT}"
            )
            return
        if self._clock() - self._start > TIMEOUT_S:
            self.message.emit(
                f"Auftrag Nr. {self.job_id} liegt noch in der Warteschlange von „{self.printer}“."
            )
            self.stop()
            return
        ahead = state.jobs.index(job)
        wait = f", {ahead} Auftrag davor" if ahead == 1 else f", {ahead} Aufträge davor" if ahead else ""
        self.message.emit(f"Auftrag Nr. {self.job_id} wird an „{self.printer}“ übertragen …{wait}")
