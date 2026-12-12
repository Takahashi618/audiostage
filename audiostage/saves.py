"""セーブ枠。

番号の枠（既定 10）とオートセーブの枠（番号 0）を持つ。ファイルは slot01.json〜 と autosave.json。
中身は {"format", "version", "saved_at", "meta", "data"}。meta は一覧で読む情報（ゲームが決める）。

- 書くときは一時ファイルから置き換え、前のファイルは読めるときだけ .bak に残す
- 本体が読めなければ .bak から読む（読めたことを LoadedSave.recovered で知らせる）
- 壊れた枠は「読み込めないデータ」と読む。空きと読まない（上書きの前に確かめられるように）
- ゲームより新しい版のデータは読まない。古い版は migrate で直してから渡す
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import storage
from .i18n import join, tr

log = logging.getLogger(__name__)

SAVE_FORMAT = "audiostage.save"
# 名前を変える前の印。読むときだけ受け付ける（書くときは SAVE_FORMAT）
OLD_FORMATS = ("audio_game_kit.save",)
AUTOSAVE = 0

EMPTY = "empty"
OK = "ok"
BROKEN = "broken"
NEWER = "newer"


class SaveError(Exception):
    """セーブを読めない、書けない。str(e) は利用者に読む文。"""


@dataclass
class SlotInfo:
    slot: int
    state: str
    meta: dict = field(default_factory=dict)
    saved_at: datetime | None = None
    version: int | None = None
    #: 本体が読めず .bak から読んだ
    recovered: bool = False

    @property
    def usable(self) -> bool:
        return self.state == OK


@dataclass
class LoadedSave:
    data: Any
    info: SlotInfo

    @property
    def recovered(self) -> bool:
        return self.info.recovered


def _valid(doc: Any) -> bool:
    return (isinstance(doc, dict) and doc.get("format") in (SAVE_FORMAT, *OLD_FORMATS)
            and isinstance(doc.get("version"), int) and not isinstance(doc.get("version"), bool)
            and isinstance(doc.get("meta", {}), dict) and "data" in doc)


def _file_valid(path: Path) -> bool:
    """そのファイル自身（.bak は見ない）が、読めるセーブか。"""
    try:
        return _valid(json.loads(Path(path).read_bytes().decode("utf-8-sig")))
    except (OSError, ValueError):
        return False


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")


def format_when(when: datetime, now: datetime | None = None) -> str:
    """「12 月 10 日 21 時 5 分」（英語は「December 10, 21:05」）。年が違えば年も付ける。"""
    now = now or datetime.now()
    other_year = when.year != now.year
    en_date = f"{_MONTHS[when.month - 1]} {when.day}" + (f", {when.year}" if other_year else "")
    return tr((f"{when.year} 年 " if other_year else "") + f"{when.month} 月 {when.day} 日 {when.hour} 時 {when.minute} 分",
              f"{en_date}, {when.hour}:{when.minute:02d}")


class SaveSlots:
    def __init__(self, folder: Path, version: int = 1, count: int = 10,
                 describe: Callable[[dict], str] | None = None,
                 migrate: Callable[[Any, int], Any] | None = None,
                 clock: Callable[[], datetime] = datetime.now) -> None:
        """folder: 置き場所。version: いまのゲームのセーブの版。count: 番号の枠の数。

        describe(meta): 一覧で読む中身（「はじまりの村、レベル 4」）。None なら中身を読まない。
        migrate(data, 古い版): 古い版のデータを今の版に直して返す。None なら古い版もそのまま渡す。
        """
        if count < 1:
            raise ValueError("count must be at least 1")
        self.folder = Path(folder)
        self.version = version
        self.count = count
        self.describe = describe
        self.migrate = migrate
        self.clock = clock

    # --- 名前 ---

    def path(self, slot: int) -> Path:
        self._check_slot(slot)
        return self.folder / ("autosave.json" if slot == AUTOSAVE else f"slot{slot:02d}.json")

    def _check_slot(self, slot: int) -> None:
        if not isinstance(slot, int) or not 0 <= slot <= self.count:
            raise ValueError(f"no such slot: {slot!r}")

    @staticmethod
    def slot_name(slot: int) -> str:
        return tr("オートセーブ", "Autosave") if slot == AUTOSAVE else tr(f"{slot} 番", f"Slot {slot}")

    # --- 調べる ---

    def info(self, slot: int) -> SlotInfo:
        path = self.path(slot)
        if not path.exists() and not storage.backup_path(path).exists():
            return SlotInfo(slot, EMPTY)
        loaded = storage.read_json(path, check=_valid)
        if not loaded.found:
            return SlotInfo(slot, BROKEN)
        doc = loaded.data
        when = None
        try:
            when = datetime.fromisoformat(doc.get("saved_at", ""))
        except (TypeError, ValueError):
            pass
        state = NEWER if doc["version"] > self.version else OK
        return SlotInfo(slot, state, dict(doc.get("meta", {})), when, doc["version"],
                        recovered=loaded.source == "backup")

    def slots(self, include_autosave: bool = True) -> list[SlotInfo]:
        """一覧（オートセーブを先頭に）。"""
        numbers = ([AUTOSAVE] if include_autosave else []) + list(range(1, self.count + 1))
        return [self.info(n) for n in numbers]

    def label(self, info: SlotInfo) -> str:
        """一覧で読む文。「3 番、はじまりの村、レベル 4、12 月 10 日 21 時 5 分」。"""
        name = self.slot_name(info.slot)
        if info.state == EMPTY:
            return tr(f"{name}、空き", f"{name}, empty")
        if info.state == BROKEN:
            return tr(f"{name}、読み込めないデータ", f"{name}, unreadable data")
        if info.state == NEWER:
            return tr(f"{name}、新しい版のデータ", f"{name}, data from a newer version")
        parts = [name]
        if self.describe is not None:
            try:
                text = self.describe(info.meta)
            except Exception as e:  # noqa: BLE001 -- 一覧は出す
                log.warning("describe failed for slot %s: %s: %s", info.slot, type(e).__name__, e)
                text = ""
            if text:
                parts.append(text)
        if info.saved_at is not None:
            parts.append(format_when(info.saved_at, self.clock()))
        return join(parts)

    # --- 読み書き ---

    def save(self, slot: int, data: Any, meta: dict | None = None) -> SlotInfo:
        """保存する。書けなければ SaveError。"""
        when = self.clock().replace(microsecond=0)
        doc = {"format": SAVE_FORMAT, "version": self.version, "saved_at": when.isoformat(),
               "meta": dict(meta or {}), "data": data}
        try:
            payload = storage.to_json_bytes(doc)
        except (TypeError, ValueError) as e:
            raise SaveError(tr("保存できない中身があります", "The game state contains something that cannot be saved")) from e
        path = self.path(slot)
        try:
            storage.write_atomic(path, payload, keep_backup=_file_valid)
        except OSError as e:
            log.error("save slot %s failed: %s: %s", slot, type(e).__name__, e)
            raise SaveError(tr("保存できませんでした", "Could not save")) from e
        log.info("saved slot %s", slot)
        return SlotInfo(slot, OK, dict(meta or {}), when, self.version)

    def load(self, slot: int) -> LoadedSave:
        """読む。読めなければ SaveError（文は利用者に読む）。"""
        path = self.path(slot)
        info = self.info(slot)
        name = self.slot_name(slot)
        if info.state == EMPTY:
            raise SaveError(tr(f"{name}は空きです", f"{name} is empty"))
        if info.state == BROKEN:
            raise SaveError(tr(f"{name}のデータは壊れていて読み込めません", f"The data in {name} is damaged and cannot be loaded"))
        if info.state == NEWER:
            raise SaveError(tr(f"{name}は、このゲームより新しい版のデータなので読み込めません",
                               f"{name} was saved by a newer version of this game, so it cannot be loaded"))
        doc = storage.read_json(path, check=_valid).data
        data = doc["data"]
        if doc["version"] < self.version and self.migrate is not None:
            try:
                data = self.migrate(data, doc["version"])
            except Exception as e:  # noqa: BLE001
                log.error("migrate slot %s from v%s failed: %s: %s", slot, doc["version"], type(e).__name__, e)
                raise SaveError(tr(f"{self.slot_name(slot)}の古い版のデータを直せませんでした",
                                   f"Could not update the old data in {self.slot_name(slot)}")) from e
        if info.recovered:
            log.warning("slot %s loaded from backup", slot)
        return LoadedSave(data, info)

    def delete(self, slot: int) -> None:
        """枠を空きにする（控えも消す）。"""
        path = self.path(slot)
        for p in (path, storage.backup_path(path)):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
