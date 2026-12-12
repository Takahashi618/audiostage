"""書き込みの安全な保存と、置き場所の決め方。

- 書くときは一時ファイルに書いてから置き換える。前のファイルは、読めるときだけ .bak に残す
  （壊れたファイルで良い控えを上書きしないため）
- 読むときは本体が読めなければ .bak を読む
- 書き込む物（設定、キー、セーブ）は「データのフォルダ」に置く。環境変数 AUDIOSTAGE_DATA_DIR があればそこ
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

#: 書き込む物を置くフォルダを差し替える環境変数（テストは一時フォルダにする）
DATA_DIR_ENV = "AUDIOSTAGE_DATA_DIR"
#: "1" なら読み上げも音も出さない
SILENT_ENV = "AUDIOSTAGE_SILENT"

#: 置き換えが断られたとき（ウイルス対策がつかんでいるときなど）にやり直す回数
_REPLACE_TRIES = 5


def is_silent() -> bool:
    return os.environ.get(SILENT_ENV, "") == "1"


def is_frozen() -> bool:
    """exe（PyInstaller）として動いているか。"""
    return bool(getattr(sys, "frozen", False))


def resource_root(game_root: Path) -> Path:
    """読むだけの物（音、データ）の置き場所。exe のときは展開先。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass)
    return Path(game_root)


def data_dir(game_name: str, game_root: Path) -> Path:
    """書き込む物の置き場所を決め、無ければ作る。

    1. 環境変数 AUDIOSTAGE_DATA_DIR
    2. exe のとき: exe の隣の data。書けなければ %APPDATA%\\<ゲーム名>
    3. ソースから動かすとき: ゲームのフォルダの data
    """
    env = os.environ.get(DATA_DIR_ENV)
    if env:
        path = Path(env)
    elif is_frozen():
        path = Path(sys.executable).resolve().parent / "data"
        if not _writable(path):
            base = os.environ.get("APPDATA") or str(Path.home())
            path = Path(base) / game_name
    else:
        path = Path(game_root) / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write_test"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def _replace(src: str | Path, dst: str | Path) -> None:
    for i in range(_REPLACE_TRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == _REPLACE_TRIES - 1:
                raise
            time.sleep(0.05 * (i + 1))


def write_atomic(path: Path, data: bytes,
                 keep_backup: Callable[[Path], bool] | bool = True) -> None:
    """一時ファイルに書いてから置き換える。失敗したら例外（OSError）を出し、前のファイルは残る。

    keep_backup: 前のファイルを .bak に残すか。関数なら、前のファイルを渡して True のときだけ残す
    （前のファイルが壊れていれば残さない、のように使う）。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            keep = keep_backup(path) if callable(keep_backup) else keep_backup
            if keep:
                _replace(path, backup_path(path))
        _replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def to_json_bytes(obj: Any) -> bytes:
    """人が読んで直せる JSON（字下げ 2、日本語はそのまま、改行は LF）。"""
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _json_ok(path: Path) -> bool:
    try:
        json.loads(path.read_bytes().decode("utf-8-sig"))
        return True
    except (OSError, ValueError):
        return False


def write_json(path: Path, obj: Any) -> None:
    """JSON を安全に書く。前のファイルは、JSON として読めるときだけ .bak に残す。"""
    write_atomic(Path(path), to_json_bytes(obj), keep_backup=_json_ok)


@dataclass
class Loaded:
    """read_json の結果。"""

    data: Any = None
    #: "main"（本体を読めた）、"backup"（本体が読めず .bak を読んだ）、"none"（どちらも無い、または読めない）
    source: str = "none"
    #: 本体が読めなかった理由（読めたときと、本体が無いときは None）
    problem: str | None = None

    @property
    def found(self) -> bool:
        return self.source != "none"


def _read(path: Path) -> tuple[Any, str | None]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError as e:
        return None, f"{type(e).__name__}: {e}"
    try:
        return json.loads(raw.decode("utf-8-sig")), None
    except (UnicodeDecodeError, ValueError) as e:
        return None, f"{type(e).__name__}: {e}"


def read_json(path: Path, check: Callable[[Any], bool] | None = None) -> Loaded:
    """JSON を読む。本体が無いか読めなければ .bak を読む。

    check: 読めた中身が使える形かを見る関数。False なら壊れているとして扱う。
    """
    path = Path(path)
    data, problem = _read(path)
    exists = path.exists()
    if exists and problem is None and (check is None or check(data)):
        return Loaded(data, "main")
    if exists and problem is None:
        problem = "unexpected shape"
    bak = backup_path(path)
    bdata, bproblem = _read(bak)
    if bak.exists() and bproblem is None and (check is None or check(bdata)):
        if exists:
            log.warning("read %s failed (%s); using backup", path.name, problem)
        return Loaded(bdata, "backup", problem)
    if exists:
        log.warning("read %s failed (%s); no usable backup", path.name, problem)
    return Loaded(None, "none", problem)
