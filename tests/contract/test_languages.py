"""Every language has the same words, keeps the blanks that get filled in, and has a name for every page."""
import json
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "apps" / "web" / "src"
FILES = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (SRC / "languages").glob("*.json")}


def test_the_languages_match():
    first, *rest = FILES.values()
    assert len(FILES) >= 2 and all(set(words) == set(first) for words in rest)
    for words in FILES.values():
        assert all(said.strip() and re.findall(r"{\w+}", said) == re.findall(r"{\w+}", english) for english, said in words.items())


def test_every_page_has_a_name_in_each_language():
    labels = {label for f in ("App.tsx", "modules.ts") for label in re.findall(r'\{ id: "[^"]+", label: "([^"]+)"', (SRC / f).read_text(encoding="utf-8"))}
    assert len(labels) > 40
    for name, words in FILES.items():
        assert not labels - set(words), name
