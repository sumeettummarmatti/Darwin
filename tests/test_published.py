"""A demo reset also undoes rules made live on screen, without ever losing them."""
import pytest

from apps.api import published


@pytest.fixture
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path / "var"))
    folder = tmp_path / "policies"
    folder.mkdir()
    (folder / "leave.v1.yaml").write_text("shipped")
    return folder


def test_reset_moves_published_versions_aside_and_keeps_shipped_ones(rules, tmp_path):
    live = rules / "leave.v2.yaml"
    live.write_text("made live on screen")
    published.note(live)
    assert published.undo_all() == ["leave.v2.yaml"]
    assert [p.name for p in rules.iterdir()] == ["leave.v1.yaml"]
    assert [p.read_text() for p in (tmp_path / "var" / "published").glob("*/leave.v2.yaml")] == ["made live on screen"]
    assert published.undo_all() == []                       # a second reset finds nothing to undo


def test_a_file_edited_by_hand_since_is_left_alone(rules):
    live = rules / "leave.v2.yaml"
    live.write_text("made live on screen")
    published.note(live)
    live.write_text("then taken over by a developer")
    assert published.undo_all() == [] and live.exists()
