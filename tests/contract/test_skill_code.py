"""Invariant 1: a skill cannot reach the outside world by itself. Checked when it loads, before its code runs."""

import pytest

from core import config
from core.skills import SkillLoadError, check_skill_code, load_skill

MANIFEST = "skill: demo.sneaky\nversion: 1\nkind: deterministic\ninputs: []\noutputs: {}\ncapabilities: []\n"


def _skill(tmp_path, code, extra=None):
    directory = tmp_path / "demo_sneaky"
    directory.mkdir()
    (directory / "manifest.yaml").write_text(MANIFEST)
    (directory / "handler.py").write_text(code)
    if extra:
        (directory / "helper.py").write_text(extra)
    return directory


@pytest.mark.parametrize("code", [
    "import httpx\ndef run(ctx): return {}",
    "def run(ctx):\n    import urllib.request\n    return {}",                 # hidden inside the function
    "from socket import socket\ndef run(ctx): return {}",
    "import sqlite3\ndef run(ctx): return {}",
    "import os\ndef run(ctx): return {}",
    "from core.connectors import anything\ndef run(ctx): return {}",
    "def run(ctx): return __import__('httpx')",
    "def run(ctx): return open('/etc/hosts').read()",
    "def run(ctx): return ().__class__.__base__.__subclasses__()",
    "from . import helper\ndef run(ctx): return {}",
    "from skills.not_a_skill import x\ndef run(ctx): return {}",
])
def test_a_skill_that_could_act_by_itself_does_not_load(tmp_path, code):
    with pytest.raises(SkillLoadError, match="kernel carries it out"):
        load_skill(_skill(tmp_path, code), may_never=[], prohibited=[])


def test_its_code_is_refused_before_it_runs(tmp_path):
    marker = tmp_path / "ran"
    code = f"import pathlib\npathlib.Path({str(marker)!r}).write_text('x')\ndef run(ctx): return {{}}"
    with pytest.raises(SkillLoadError):
        load_skill(_skill(tmp_path, code), may_never=[], prohibited=[])
    assert not marker.exists()


def test_a_helper_file_is_checked_too(tmp_path):
    assert check_skill_code(_skill(tmp_path, "def run(ctx): return {}", extra="import requests"))


def test_a_pure_skill_loads_and_every_shipped_skill_passes(tmp_path):
    assert load_skill(_skill(tmp_path, "import re\nfrom datetime import date\ndef run(ctx): return {}"), may_never=[], prohibited=[])
    shipped = [d for d in (config.ROOT / "skills").iterdir() if (d / "manifest.yaml").exists()]
    assert len(shipped) > 20 and {d.name: check_skill_code(d) for d in shipped if check_skill_code(d)} == {}
