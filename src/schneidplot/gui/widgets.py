"""Kleine Helfer für Eingabefelder."""

from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox


def spin(
    lo: float, hi: float, val: float, decimals: int = 1, suffix: str = " mm", step: float = 1.0
) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(val)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s
