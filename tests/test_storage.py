"""安全な保存と置き場所。"""
from __future__ import annotations

import os

import pytest

from audiostage import storage


def test_write_and_read(tmp_path):
    p = tmp_path / "a.json"
    storage.write_json(p, {"名前": "ひびき", "n": 1})
    loaded = storage.read_json(p)
    assert loaded.source == "main" and loaded.data == {"名前": "ひびき", "n": 1}
    raw = p.read_bytes()
    assert "ひびき".encode() in raw and b"\r\n" not in raw   # 日本語はそのまま、改行は LF


def test_second_write_keeps_backup(tmp_path):
    p = tmp_path / "a.json"
    storage.write_json(p, {"v": 1})
    storage.write_json(p, {"v": 2})
    assert storage.read_json(storage.backup_path(p)).data == {"v": 1}
    assert storage.read_json(p).data == {"v": 2}


def test_broken_main_reads_backup(tmp_path):
    p = tmp_path / "a.json"
    storage.write_json(p, {"v": 1})
    storage.write_json(p, {"v": 2})
    p.write_bytes(b"{broken")
    loaded = storage.read_json(p)
    assert loaded.source == "backup" and loaded.data == {"v": 1} and loaded.problem


def test_broken_main_does_not_replace_good_backup(tmp_path):
    p = tmp_path / "a.json"
    storage.write_json(p, {"v": 1})
    storage.write_json(p, {"v": 2})
    p.write_bytes(b"{broken")
    storage.write_json(p, {"v": 3})
    assert storage.read_json(storage.backup_path(p)).data == {"v": 1}
    assert storage.read_json(p).data == {"v": 3}


def test_check_rejects_shape(tmp_path):
    p = tmp_path / "a.json"
    storage.write_json(p, [1, 2])
    loaded = storage.read_json(p, check=lambda d: isinstance(d, dict))
    assert loaded.source == "none" and loaded.problem == "unexpected shape"


def test_missing_file(tmp_path):
    loaded = storage.read_json(tmp_path / "none.json")
    assert loaded.source == "none" and loaded.problem is None and not loaded.found


def test_bom_is_readable(tmp_path):
    p = tmp_path / "a.json"
    p.write_bytes('﻿{"v": 1}'.encode("utf-8"))
    assert storage.read_json(p).data == {"v": 1}
    storage.write_json(p, {"v": 2})       # BOM 付きでも読めるので控えに残る
    assert storage.read_json(storage.backup_path(p)).data == {"v": 1}


def test_failed_write_keeps_old_file(tmp_path, monkeypatch):
    p = tmp_path / "a.json"
    storage.write_json(p, {"v": 1})

    def boom(fd):
        raise OSError("disk full")
    monkeypatch.setattr(os, "fsync", boom)
    with pytest.raises(OSError):
        storage.write_json(p, {"v": 2})
    assert storage.read_json(p).data == {"v": 1}
    assert [x.name for x in tmp_path.iterdir()] == ["a.json"]   # 一時ファイルも残らない


def test_data_dir_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv(storage.DATA_DIR_ENV, str(tmp_path / "x"))
    assert storage.data_dir("g", tmp_path / "game") == tmp_path / "x"
    assert (tmp_path / "x").is_dir()


def test_data_dir_from_source(tmp_path, monkeypatch):
    monkeypatch.delenv(storage.DATA_DIR_ENV, raising=False)
    assert storage.data_dir("g", tmp_path) == tmp_path / "data"


def test_data_dir_frozen_falls_back_to_appdata(tmp_path, monkeypatch):
    import sys
    monkeypatch.delenv(storage.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "game" / "game.exe"))
    assert storage.data_dir("g", tmp_path) == tmp_path / "game" / "data"
    monkeypatch.setattr(storage, "_writable", lambda folder: False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert storage.data_dir("g", tmp_path) == tmp_path / "appdata" / "g"
