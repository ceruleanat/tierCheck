# tests/test_coach_library.py
import json
import shutil

import pytest

from coach.library import SOPS, LibraryError, load_library


@pytest.fixture
def copy_with(tmp_path):
    """A copy of the SOP folder with one file changed by a function."""
    def change(name, edit):
        folder = tmp_path / "sops"
        shutil.copytree(SOPS, folder)
        data = json.loads((folder / name).read_text(encoding="utf-8"))
        edit(data)
        (folder / name).write_text(json.dumps(data), encoding="utf-8")
        return folder
    return change


def test_twelve_sops_load_with_steps_checks_and_handoff_details():
    library = load_library()
    assert len(library.sops) == 12
    for sop in library.sops.values():
        assert len(sop.steps) >= 3, f"{sop.id} is too short to coach anyone through"
        assert all(step.do and step.check for step in sop.steps), sop.id
        assert len(sop.handoff) >= 2, sop.id


def test_the_urgent_rules_load():
    assert {rule.id for rule in load_library().urgent} == {"outage", "safety", "stolen-account", "private-data"}


@pytest.mark.parametrize("edit, complaint", [
    (lambda data: data.pop("steps"), "steps"),
    (lambda data: data["steps"][0].pop("check"), "check"),
    (lambda data: data["steps"][0].update(check="  "), "check"),
    (lambda data: data.update(id="something-else"), "id"),
    (lambda data: data.update(symptoms=[]), "symptoms"),
    (lambda data: data.update(symptoms="a word, not a list"), "symptoms"),
])
def test_a_malformed_sop_is_refused_by_name(copy_with, edit, complaint):
    with pytest.raises(LibraryError, match=rf"zoom-class\.json.*{complaint}"):
        load_library(copy_with("zoom-class.json", edit))


def test_a_file_that_is_not_json_is_refused_by_name(copy_with):
    folder = copy_with("zoom-class.json", lambda data: None)
    (folder / "zoom-class.json").write_text("{", encoding="utf-8")
    with pytest.raises(LibraryError, match=r"zoom-class\.json"):
        load_library(folder)
