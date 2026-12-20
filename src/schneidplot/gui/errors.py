"""
Unerwartete Fehler sichtbar machen.

Das fertige Programm läuft ohne Konsole, sys.stderr ist dort None. Eine Ausnahme in einem
Qt-Slot würde sonst spurlos verschwinden, und für den Benutzer „passiert einfach nichts“.
Jeder Fehler landet deshalb in einer Logdatei und wird als Dialog gezeigt.
"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from schneidplot import __version__

APP_NAME = "SchneidPlot"
_showing = False  # kein zweiter Dialog, solange einer offen ist


def log_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return base / "SchneidPlot" / "fehler.log"
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "schneidplot" / "fehler.log"


def write_log(text: str, path: Path | None = None) -> Path | None:
    """Fehlertext mit Zeitstempel anhängen. Gibt den Pfad zurück, None, wenn das nicht ging."""
    path = path or log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} · SchneidPlot {__version__}\n{text}\n")
    except OSError:
        return None
    return path


def show_error(text: str, path: Path | None) -> None:
    """Dialog im Hauptthread. Darf selbst nie eine Ausnahme werfen."""
    global _showing
    if _showing:
        return
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        if QApplication.instance() is None:
            return
        _showing = True
        last = text.strip().splitlines()[-1] if text.strip() else ""
        where = f"\n\nDetails stehen in:\n{path}" if path else ""
        box = QMessageBox(
            QMessageBox.Critical, APP_NAME, f"Ein unerwarteter Fehler ist aufgetreten:\n\n{last}{where}"
        )
        box.setDetailedText(text)
        box.exec()
    except Exception:  # noqa: BLE001
        pass
    finally:
        _showing = False


def excepthook(exc_type, exc, tb) -> None:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    if sys.stderr is not None:
        sys.stderr.write(text)
    if issubclass(exc_type, KeyboardInterrupt):
        return
    show_error(text, write_log(text))


def thread_excepthook(args: threading.ExceptHookArgs) -> None:
    """Fehler in Hintergrund-Threads nur protokollieren, Dialoge gehören in den Hauptthread."""
    text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    if sys.stderr is not None:
        sys.stderr.write(text)
    write_log(f"(Thread {args.thread.name if args.thread else '?'})\n{text}")


def install() -> None:
    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook
