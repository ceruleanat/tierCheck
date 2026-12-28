# tests/test_tiercheck_setup.py
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from coach.ledger import FileLedger
from try_ledger import stopped, tried

HERE = Path(__file__).resolve().parents[1]
# Every sample is answered from saved files, so this opens each file the site reads.
TRY_IT = """
from fastapi.testclient import TestClient
from coach.samples import SHOWN
from tiercheck_app import app
site = TestClient(app)
assert site.get("/").status_code == site.get("/static/app.js").status_code == 200
print(*(site.post("/answer", json={"sample": name}).status_code for name in SHOWN))
"""


def lines(word):
    text = (HERE / "Dockerfile").read_text(encoding="utf-8")
    return [line.split()[1:] for line in text.splitlines() if line.startswith(f"{word} ")]


@pytest.fixture
def server(tmp_path):
    """A folder holding only what the Dockerfile copies."""
    for *sources, target in lines("COPY"):
        for source in sources:
            found = HERE / source
            if found.is_dir():
                shutil.copytree(found, tmp_path / target, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                (tmp_path / target).mkdir(exist_ok=True)
                shutil.copy(found, tmp_path / target)
    return tmp_path


def test_the_server_gets_only_the_files_it_needs(server):
    assert all("*" not in part and part != "." for copied in lines("COPY") for part in copied)
    assert {file.name for file in (server / "tickets").iterdir()} == {"practice.json", "vague.json"}, (
        "the tickets kept for the last tests never go on the server")
    assert not list(server.glob("score*.py")) and not (server / "tests").exists()


@pytest.mark.parametrize("name", [".gitignore", ".dockerignore", ".gcloudignore"])
def test_the_closed_tickets_and_secrets_are_kept_out_of_every_upload(name):
    left_out = (HERE / name).read_text(encoding="utf-8").splitlines()
    closed = {"tickets/held-back.json", "tickets/" + "final" + "-check.json"}
    assert closed | {".env", ".spending.sqlite3*"} <= set(left_out)


@pytest.mark.parametrize("name", ["README.md", "templates/index.html"])
def test_nothing_says_the_tickets_were_written_with_no_ai(name):
    text = (HERE / name).read_text(encoding="utf-8")
    assert not re.search(r"without\s+(any\s+|an\s+)?AI\b", text, re.IGNORECASE), "nothing here can prove that claim"


def test_the_database_check_passes_on_a_ledger_that_works_and_fails_on_one_that_does_not(tmp_path):
    class Forgetful(FileLedger):
        def give_back(self, day, amount):
            pass

    assert all(right for _, right in tried(lambda: FileLedger(tmp_path / "good"), "a day"))
    assert not all(right for _, right in tried(lambda: Forgetful(tmp_path / "bad"), "a day"))


def test_the_daily_limit_check_passes_on_a_ledger_that_works_and_fails_on_one_with_no_limit(tmp_path):
    class Limitless(FileLedger):
        def hold(self, day, amount, cap):
            return super().hold(day, amount, cap * 10)

    checks = list(stopped(lambda: FileLedger(tmp_path / "good"), "a day"))
    assert all(right for _, right in checks) and "$0.25" in checks[-1][0]
    assert not all(right for _, right in stopped(lambda: Limitless(tmp_path / "bad"), "a day"))


def test_the_site_runs_from_those_files_alone(server):
    clean = {name: value for name, value in os.environ.items() if not name.startswith(("ANTHROPIC", "PYTHONPATH"))}
    done = subprocess.run([sys.executable, "-c", TRY_IT], cwd=server, env=clean, capture_output=True, text=True,
                          timeout=60)
    assert done.stdout.split() == ["200"] * 6, done.stderr


def test_the_server_keeps_no_visit_log_and_has_the_shared_database():
    dockerfile = (HERE / "Dockerfile").read_text(encoding="utf-8")
    assert "--no-access-log" in dockerfile, "a visit log would keep visitors' addresses"
    assert "-r requirements-cloud.txt" in dockerfile and "USER demo" in dockerfile
