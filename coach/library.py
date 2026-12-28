# coach/library.py
import json
from dataclasses import dataclass
from pathlib import Path

SOPS = Path(__file__).resolve().parents[1] / "sops"
URGENT_FILE = "always-escalate.json"


class LibraryError(ValueError):
    """An SOP file that cannot be used, named in the message."""


@dataclass(frozen=True)
class Step:
    do: str
    check: str


@dataclass(frozen=True)
class Sop:
    id: str
    title: str
    symptoms: tuple[str, ...]
    steps: tuple[Step, ...]
    handoff: tuple[str, ...]


@dataclass(frozen=True)
class UrgentRule:
    id: str
    title: str
    why: str
    message: str
    before_ai: bool
    phrases: tuple[str, ...]


@dataclass(frozen=True)
class Library:
    sops: dict[str, Sop]
    urgent: tuple[UrgentRule, ...]


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as problem:
        raise LibraryError(f"{path.name}: cannot be read ({problem})") from problem


def _text(data, key, where):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise LibraryError(f"{where}: {key} is missing or empty")
    return value


def _flag(data, key, where):
    if not isinstance(data.get(key), bool):
        raise LibraryError(f"{where}: {key} must be true or false")
    return data[key]


def _items(data, key, where):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, list) or not value:
        raise LibraryError(f"{where}: {key} must be a list with something in it")
    return value


def _texts(data, key, where):
    values = _items(data, key, where)
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise LibraryError(f"{where}: {key} has an entry that is not text")
    return tuple(values)


def _sop(path):
    data = _read(path)
    sop_id = _text(data, "id", path.name)
    if sop_id != path.stem:
        raise LibraryError(f"{path.name}: id is {sop_id}, not the file's name")
    steps = tuple(
        Step(_text(step, "do", f"{path.name}, step {number}"), _text(step, "check", f"{path.name}, step {number}"))
        for number, step in enumerate(_items(data, "steps", path.name), start=1)
    )
    return Sop(sop_id, _text(data, "title", path.name), _texts(data, "symptoms", path.name), steps,
               _texts(data, "handoff", path.name))


def _urgent(path):
    return tuple(
        UrgentRule(_text(rule, "id", path.name), _text(rule, "title", path.name), _text(rule, "why", path.name),
                   _text(rule, "message", path.name), _flag(rule, "before_ai", path.name),
                   _texts(rule, "phrases", path.name))
        for rule in _items(_read(path), "rules", path.name)
    )


def load_library(folder=SOPS):
    """Every SOP in a folder, and the problems that skip the steps and go straight up."""
    paths = sorted(path for path in Path(folder).glob("*.json") if path.name != URGENT_FILE)
    return Library({path.stem: _sop(path) for path in paths}, _urgent(Path(folder) / URGENT_FILE))
