"""設定の宣言、寛容な読み込み、保存。"""
from __future__ import annotations

import json

import pytest

from audiostage.settings import Choice, Range, Settings, Toggle, base_settings


def test_range_coerce():
    r = Range("v", "音量", 100, minimum=0, maximum=150, step=5)
    assert r.coerce(200) == 150
    assert r.coerce(-3) == 0
    assert r.coerce(52) == 50 and isinstance(r.coerce(52.0), int)
    assert r.adjust(150, 1) == 150
    with pytest.raises(ValueError):
        r.coerce("50")
    with pytest.raises(ValueError):
        r.coerce(True)
    with pytest.raises(ValueError):
        r.coerce(float("nan"))


def test_range_float():
    r = Range("s", "速さ", 1.0, minimum=0.5, maximum=2.0, step=0.1, unit="倍")
    assert r.coerce(1.23) == 1.2
    assert r.display(1.2) == "1.2倍"


def test_choice_is_strict_about_type():
    c = Choice("d", "下げる", -12, options=[(0, "下げない"), (-12, "ふつう")])
    assert c.coerce(0) == 0
    with pytest.raises(ValueError):
        c.coerce(False)
    with pytest.raises(ValueError):
        c.coerce(-6)
    assert c.adjust(0, 1) == -12 and c.adjust(-12, 1) == -12   # 端で止まる
    assert c.display(-12) == "ふつう"


def test_toggle():
    t = Toggle("t", "ヒント", True)
    assert t.display(True) == "入" and t.adjust(True, 1) is False
    with pytest.raises(ValueError):
        t.coerce(1)


def test_change_listener_only_on_change(tmp_path):
    s = Settings(base_settings(), tmp_path / "s.json")
    seen = []
    s.on_change(lambda k, v: seen.append((k, v)))
    s.set("volume_bgm", 100)
    assert seen == []
    s.adjust("volume_bgm", -1)
    assert seen == [("volume_bgm", 95)]
    assert s.line("volume_bgm") == "BGM の音量、95"


def test_load_is_forgiving(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"volume_bgm": 40, "volume_se": "大", "duck_db": -7,
                             "verbosity": "brief", "unknown": 1, "volume_ui": 999}), encoding="utf-8")
    s = Settings(base_settings(), p)
    problems = s.load()
    assert s["volume_bgm"] == 40
    assert s["volume_se"] == 100          # 型が違う → 既定
    assert s["duck_db"] == -12            # 選択肢に無い → 既定
    assert s["verbosity"] == "brief"
    assert s["volume_ui"] == 150          # 範囲に収める
    assert any("unknown" in p for p in problems)


def test_load_broken_uses_backup(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(base_settings(), p)
    s.set("volume_bgm", 30)
    assert s.save()
    s.set("volume_bgm", 60)
    assert s.save()
    p.write_bytes(b"\x00\x01")
    s2 = Settings(base_settings(), p)
    problems = s2.load()
    assert s2["volume_bgm"] == 30 and problems


def test_load_broken_without_backup_uses_defaults(tmp_path):
    p = tmp_path / "s.json"
    p.write_bytes(b"{")
    s = Settings(base_settings(), p)
    assert s.load() and s["volume_bgm"] == 100


def test_save_failure_returns_false(tmp_path):
    folder = tmp_path / "s.json"
    folder.mkdir()                        # ファイルの所にフォルダがある
    s = Settings(base_settings(), folder)
    assert s.save() is False


def test_duplicate_keys_rejected():
    with pytest.raises(ValueError):
        Settings([Toggle("a", "A", True), Toggle("a", "B", False)])
