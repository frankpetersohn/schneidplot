"""Gemeinsame Testhilfen. Alle Tests nutzen die Schriften aus tests/fonts."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FONTS = Path(__file__).parent / "fonts"


@pytest.fixture(scope="session")
def font_index(tmp_path_factory):
    from schneidplot.text.fonts import FontIndex

    index = FontIndex([FONTS], tmp_path_factory.mktemp("cache") / "fonts.json")
    index.scan()
    return index
