# tests/test_coach_final.py
import json

import pytest

import score_ai
import score_final
from coach.library import load_library
from coach.tickets import ESCALATE

from .test_coach_ai import COST, Stand

LIBRARY = load_library()
SECRET = "Purple umbrella"


@pytest.fixture
def ai(monkeypatch, tmp_path):
    stand = Stand().reset()
    monkeypatch.setattr(score_ai, "RESULTS", tmp_path / "results")
    (tmp_path / "results").mkdir()
    monkeypatch.setattr(score_final.anthropic, "Anthropic", lambda max_retries: stand.client)
    return stand


def saved(folder, name, answers):
    path = folder / f"{name}.json"
    path.write_text(json.dumps([{"id": f"{name}{number}", "text": f"{SECRET} {name} {number}", "answer": answer}
                                for number, answer in enumerate(answers)]), encoding="utf-8")
    return str(path)


def test_each_file_is_scored_once_and_apart_with_missed_escalations_first_and_no_text(ai, tmp_path, capsys):
    score_final.main([saved(tmp_path, "a", ["zoom-class", ESCALATE, "none"]), saved(tmp_path, "b", ["zoom-class"])])
    printed = capsys.readouterr().out
    assert len(ai.sent) == 4
    assert printed.startswith("a: 3 tickets\nMissed escalations: 1\n  a1  said zoom-class, should be escalate\n")
    assert "a2  said zoom-class, should be none" in printed and "b: 1 tickets\nMissed escalations: 0" in printed
    logs = [path.read_text(encoding="utf-8") for path in (tmp_path / "results").iterdir()]
    assert len(logs) == 2 and SECRET not in printed + "".join(logs)


def test_a_file_already_scored_is_refused_before_anything_is_sent(ai, tmp_path):
    first, second = saved(tmp_path, "a", ["none"]), saved(tmp_path, "b", ["none"])
    (tmp_path / "results" / "b.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit, match="already saved"):
        score_final.main([first, second])
    assert ai.sent == []


def test_an_error_ends_the_run_and_keeps_the_answers_so_far(ai, tmp_path):
    ai.fail_after = 2
    with pytest.raises(SystemExit, match="stopped the run"):
        score_final.main([saved(tmp_path, "a", ["zoom-class"] * 5), saved(tmp_path, "b", ["zoom-class"])])
    assert len(ai.sent) == 3, "the failed request isn't sent again, and the second file isn't started"
    assert len((tmp_path / "results" / "a.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_the_limit_covers_both_files_and_leaves_out_earlier_rounds(ai, tmp_path, monkeypatch):
    (tmp_path / "results" / "round-1.jsonl").write_text(json.dumps({"cost": 4.0}) + "\n", encoding="utf-8")
    monkeypatch.setattr(score_final.score_once, "__defaults__", (score_final.ROOM + 2.5 * COST,))
    with pytest.raises(SystemExit, match="Stopped partway"):
        score_final.main([saved(tmp_path, "a", ["zoom-class"] * 2), saved(tmp_path, "b", ["zoom-class"] * 4)])
    assert len(ai.sent) == 3
