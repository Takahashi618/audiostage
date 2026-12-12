"""動作とキー、割り当ての変更、読み仮名。"""
from __future__ import annotations

import json

import pytest

from audiostage.keys import Action, KeyMap, base_actions, bind_problem, key_reading
from audiostage.scene import make_input, parse_combo


def keymap(tmp_path=None):
    actions = [*base_actions(), Action("ping", "音を鳴らす", "space"), Action("map", "地図", "m")]
    return KeyMap(actions, tmp_path / "keys.json" if tmp_path else None)


@pytest.mark.parametrize("key, reading", [
    ("f5", "エフ 5"), ("shift+f2", "シフト + エフ 2"), ("l", "エル"), ("[5]", "テンキーの 5"),
    ("space", "スペース"), ("return", "エンター"), ("enter", "テンキーのエンター"), ("3", "3"),
    ("[.]", "テンキーの ピリオド"),
])
def test_key_reading(key, reading):
    assert key_reading(key) == reading


@pytest.mark.parametrize("key", ["f10", "f12", "insert", "[+]", "left shift", "return", "escape", "up",
                                 "shift+escape", "ctrl+a"])
def test_cannot_bind(key):
    assert bind_problem(key)


@pytest.mark.parametrize("key", ["f5", "shift+f5", "a", "tab", "[5]", "space", "f11"])
def test_can_bind(key):
    assert bind_problem(key) is None


def test_bind_swaps():
    km = keymap()
    assert km.bind("status", "m") == "map"
    assert km.key_for("status") == "m" and km.key_for("map") == "f3"
    assert not km.is_default()
    km.reset()
    assert km.is_default()


def test_bind_refuses_with_reason():
    km = keymap()
    with pytest.raises(ValueError, match="F10"):
        km.bind("status", "f10")
    assert km.key_for("status") == "f3"


def test_bad_defaults_rejected():
    with pytest.raises(ValueError):
        KeyMap([Action("a", "A", "f10")])
    with pytest.raises(ValueError):
        KeyMap([Action("a", "A", "f5"), Action("b", "B", "f5")])


def test_save_and_load(tmp_path):
    km = keymap(tmp_path)
    km.bind("ping", "p")
    assert km.save()
    km2 = keymap(tmp_path)
    assert km2.load() == [] and km2.key_for("ping") == "p"


def test_load_resets_bad_items(tmp_path):
    (tmp_path / "keys.json").write_text(json.dumps({"ping": "f12", "map": "n", "gone": "x"}), encoding="utf-8")
    km = keymap(tmp_path)
    problems = km.load()
    assert km.key_for("ping") == "space" and km.key_for("map") == "n"
    assert len(problems) == 2


def test_load_duplicates_reset_all(tmp_path):
    (tmp_path / "keys.json").write_text(json.dumps({"ping": "f3", "map": "x"}), encoding="utf-8")
    km = keymap(tmp_path)
    km.load()
    assert km.is_default()


def test_make_input():
    km = keymap()
    assert make_input("return", (), km).action == "confirm"
    assert make_input("f2", ("shift",), km).action == "repeat_older"
    assert make_input("f2", (), km).action == "repeat"
    assert make_input("f2", ("ctrl",), km).action is None       # Ctrl との組み合わせは動作にしない
    assert make_input("q", (), km).action is None
    assert parse_combo("shift+f2", km).combo == "shift+f2"
    assert make_input("left shift", ("shift",), km).is_modifier
