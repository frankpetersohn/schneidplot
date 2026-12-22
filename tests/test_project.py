"""Tests für die Projektdatei."""

import json

import pytest

from schneidplot import project as pr
from schneidplot.text.spec import FontRef, TextSpec

SQUARE = [([(0.0, 0.0), (10.1234, 0.0), (10.0, 10.0), (0.0, 0.0)], True), ([(1.0, 1.0), (2.0, 2.0)], False)]


def sample():
    return pr.Project(
        pr.Material(800, 500),
        pr.Cutting(0.5, 0.25, False, True, 7.5, 30),
        [
            pr.ImportElement("logo.svg", SQUARE, pr.Transform(1 / 3, 5, 1.5, 2, 90, True)),
            pr.TextElement(TextSpec("Größe\n„Ä“", FontRef("Fira Sans", "Bold")), pr.Transform(3, 4)),
        ],
    )


def test_roundtrip(tmp_path):
    path = tmp_path / "a.schneidplot"
    pr.save_project(sample(), path)
    assert pr.load_project(path) == sample()
    assert [p.name for p in tmp_path.iterdir()] == ["a.schneidplot"]  # keine Nebendatei übrig


def test_failed_save_keeps_old_file(tmp_path, monkeypatch):
    path = tmp_path / "a.schneidplot"
    pr.save_project(sample(), path)

    def fail(*a):
        raise OSError("Datenträger voll")

    monkeypatch.setattr(pr.os, "replace", fail)
    with pytest.raises(OSError):
        pr.save_project(pr.Project(), path)
    assert pr.load_project(path) == sample()
    assert len(list(tmp_path.iterdir())) == 1


def test_missing_fields_get_defaults():
    assert pr.from_dict({"format_version": 1}) == pr.Project()


def test_newer_version():
    with pytest.raises(pr.ProjectError, match="neueren Version"):
        pr.from_dict({"format_version": 99, "app_version": "9.9"})


@pytest.mark.parametrize("content", ["", "{kaputt", "[]", "{}", '{"format_version": "x"}', "\xff\xfe"])
def test_not_a_project(tmp_path, content):
    path = tmp_path / "a.schneidplot"
    path.write_bytes(content.encode("latin-1"))
    with pytest.raises(pr.ProjectError):
        pr.load_project(path)


def test_file_not_found(tmp_path):
    with pytest.raises(pr.ProjectError):
        pr.load_project(tmp_path / "fehlt.schneidplot")


@pytest.mark.parametrize(
    "item",
    [
        {"type": "kreis"},
        {"type": "import", "polylines": []},
        {"type": "import", "polylines": [{"closed": True, "points": [[0, 0]]}]},
        {"type": "import", "polylines": [{"closed": True, "points": [[0, 0], [float("nan"), 1]]}]},
        {"type": "import", "transform": {"scale_x": 0}, "polylines": []},
        {"type": "text", "spec": {"text": "A"}},
        {"type": "text", "spec": {"text": "A", "font": {"family": "X"}, "cap_height_mm": -1}},
        "unsinn",
    ],
)
def test_invalid_items(item):
    data = json.loads(json.dumps({"format_version": 1, "items": [item]}))
    with pytest.raises(pr.ProjectError):
        pr.from_dict(data)


def test_version_4_without_speed():
    assert pr.from_dict({"format_version": 4, "cutting": {"overcut_mm": 2}}).cutting.speed_cm_s == 0


@pytest.mark.parametrize("speed", [-1, 2.5, "20", True])
def test_invalid_speed(speed):
    with pytest.raises(pr.ProjectError):
        pr.from_dict({"format_version": 5, "cutting": {"speed_cm_s": speed}})


def test_reads_version_1():
    spec = {"text": "A", "font": {"family": "X"}, "arrangement": {"type": "straight"}}
    project = pr.from_dict({"format_version": 1, "items": [{"type": "text", "spec": spec}]})
    assert project.items[0].spec.text == "A"
