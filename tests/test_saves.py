"""セーブ枠。"""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from audiostage import storage
from audiostage.saves import AUTOSAVE, BROKEN, EMPTY, NEWER, OK, SaveError, SaveSlots, format_when

NOW = datetime(2026, 12, 10, 21, 5, 30)


def slots(tmp_path, **kw):
    kw.setdefault("describe", lambda meta: meta.get("place", ""))
    kw.setdefault("clock", lambda: NOW)
    return SaveSlots(tmp_path / "saves", **kw)


def test_empty_labels(tmp_path):
    s = slots(tmp_path, count=3)
    infos = s.slots()
    assert [i.slot for i in infos] == [AUTOSAVE, 1, 2, 3]
    assert all(i.state == EMPTY for i in infos)
    assert s.label(infos[0]) == "オートセーブ、空き"
    assert s.label(infos[1]) == "1 番、空き"


def test_save_and_load(tmp_path):
    s = slots(tmp_path)
    s.save(3, {"hp": 5}, {"place": "村"})
    info = s.info(3)
    assert info.state == OK and info.meta == {"place": "村"}
    assert s.label(info) == "3 番、村、12 月 10 日 21 時 5 分"
    assert s.load(3).data == {"hp": 5}
    assert (tmp_path / "saves" / "slot03.json").exists()


def test_label_with_other_year():
    assert format_when(datetime(2025, 1, 2, 3, 4), NOW) == "2025 年 1 月 2 日 3 時 4 分"


def test_broken_slot_is_not_empty(tmp_path):
    s = slots(tmp_path)
    (tmp_path / "saves").mkdir()
    (tmp_path / "saves" / "slot01.json").write_bytes(b"{nope")
    info = s.info(1)
    assert info.state == BROKEN
    assert s.label(info) == "1 番、読み込めないデータ"
    with pytest.raises(SaveError, match="壊れて"):
        s.load(1)


def test_backup_recovers(tmp_path):
    s = slots(tmp_path)
    s.save(1, {"n": 1})
    s.save(1, {"n": 2})
    (tmp_path / "saves" / "slot01.json").write_bytes(b"")
    loaded = s.load(1)
    assert loaded.data == {"n": 1} and loaded.recovered


def test_save_over_broken_keeps_good_backup(tmp_path):
    s = slots(tmp_path)
    s.save(1, {"n": 1})
    s.save(1, {"n": 2})
    main = tmp_path / "saves" / "slot01.json"
    main.write_bytes(b"{broken")
    s.save(1, {"n": 3})
    bak = json.loads(storage.backup_path(main).read_text(encoding="utf-8"))
    assert bak["data"] == {"n": 1}


def test_newer_version_refused(tmp_path):
    slots(tmp_path, version=3).save(1, {"n": 1})
    s = slots(tmp_path, version=2)
    assert s.info(1).state == NEWER
    assert s.label(s.info(1)) == "1 番、新しい版のデータ"
    with pytest.raises(SaveError, match="新しい版"):
        s.load(1)


def test_older_version_migrated(tmp_path):
    slots(tmp_path, version=1).save(1, {"gold": 5})
    s = slots(tmp_path, version=2, migrate=lambda data, v: {**data, "items": [], "from": v})
    assert s.load(1).data == {"gold": 5, "items": [], "from": 1}


def test_old_package_name_save_is_read(tmp_path):
    # 名前を audiostage に変える前のセーブ（format が audio_game_kit.save）も読める。保存し直すと新しい印になる
    s = slots(tmp_path)
    s.save(2, {"gold": 7}, {"place": "村"})
    path = s.path(2)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["format"] = "audio_game_kit.save"
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    assert s.info(2).state == OK
    assert s.load(2).data == {"gold": 7}
    s.save(2, {"gold": 8}, {"place": "村"})
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == "audiostage.save"


def test_migrate_failure_is_save_error(tmp_path):
    slots(tmp_path, version=1).save(1, {})

    def bad(data, v):
        raise KeyError("x")
    with pytest.raises(SaveError, match="直せません"):
        slots(tmp_path, version=2, migrate=bad).load(1)


def test_unserialisable_data(tmp_path):
    with pytest.raises(SaveError):
        slots(tmp_path).save(1, {"x": object()})
    assert slots(tmp_path).info(1).state == EMPTY


def test_describe_failure_still_lists(tmp_path):
    s = slots(tmp_path, describe=lambda meta: meta["missing"])
    s.save(1, {}, {})
    assert s.label(s.info(1)) == "1 番、12 月 10 日 21 時 5 分"


def test_delete(tmp_path):
    s = slots(tmp_path)
    s.save(2, {})
    s.save(2, {})
    s.delete(2)
    assert s.info(2).state == EMPTY


def test_bad_slot_number(tmp_path):
    with pytest.raises(ValueError):
        slots(tmp_path, count=3).path(4)
