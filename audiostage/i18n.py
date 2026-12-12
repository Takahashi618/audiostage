"""読み上げる文の言語（日本語か英語）。

文は 2 つの書き方で、日本語と英語を並べて書く。

- 組み立てる文（場面を作るとき、キーを押したとき）: ``tr("日本語", "English")``。呼んだときの言語の側を返す
- import のときに決まる文（場面の help_text、Action や設定の項目の名前、表）: ``("日本語", "English")`` の組で持ち、
  読むときに ``text()`` で選ぶ。import のときはまだ言語が決まっていない（設定を読む前）ため

言語は App を作るときに 1 回だけ決める（``init``）:

1. 環境変数 AUDIOSTAGE_LANG が ja か en なら、それ（テストと確かめ用）
2. 設定の language が ja か en なら、それ（設定の画面の「言語 (Language)」で選ぶ）
3. どちらでもなければ（auto）PC の表示言語。日本語なら ja、それ以外は en

設定で言語を選び直したときは、次に起動したときから効く（作ってある場面の文は、作ったときの言語のままのため）。
"""
from __future__ import annotations

import os
import sys
from typing import Union

#: 使える言語
LANGUAGES = ("ja", "en")
#: 言語を決める環境変数（ja か en）。設定より強い
ENV_VAR = "AUDIOSTAGE_LANG"

#: 文字列か、(日本語, 英語) の組
Text = Union[str, tuple[str, str]]

_current: str | None = None


def normalize(value: object) -> str | None:
    """「ja」「en-US」「EN」などを ja / en にする。どちらでもなければ None。"""
    if not isinstance(value, str):
        return None
    head = value.strip().lower()
    if head.startswith("ja"):
        return "ja"
    if head.startswith("en"):
        return "en"
    return None


def _windows_language() -> str | None:
    try:
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return None
    # 下位 10 ビットが主言語。0x11 が日本語
    return "ja" if (int(lang_id) & 0x3FF) == 0x11 else "en"


def _posix_language() -> str | None:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value:
            return "ja" if normalize(value) == "ja" else "en"
    return None


def system_language() -> str:
    """PC の表示言語（ja か en）。日本語でなければ en。"""
    found = _windows_language() if sys.platform == "win32" else None
    return found or _posix_language() or "en"


def resolve(setting: object = None) -> str:
    """環境変数、設定の値、PC の表示言語の順に、使う言語を決める。"""
    return normalize(os.environ.get(ENV_VAR)) or normalize(setting) or system_language()


def init(setting: object = None) -> str:
    """言語を決める（App が設定を読んだ直後に呼ぶ）。"""
    global _current
    _current = resolve(setting)
    return _current


def reset() -> None:
    """決めた言語を忘れる（テスト用）。次に language を呼んだときに決め直す。"""
    global _current
    _current = None


def language() -> str:
    """いまの言語（ja か en）。init より前なら、設定なしとして決める。"""
    global _current
    if _current is None:
        _current = resolve(None)
    return _current


def is_japanese() -> bool:
    return language() == "ja"


def tr(ja: str, en: str) -> str:
    """いまの言語の側の文を返す。"""
    return ja if language() == "ja" else en


def text(value: Text) -> str:
    """文字列はそのまま、(日本語, 英語) の組はいまの言語の側を返す。"""
    if isinstance(value, tuple):
        return tr(value[0], value[1])
    return value


def join(parts: list[str]) -> str:
    """文を区切りでつなぐ。日本語は「、」、英語は「, 」。"""
    return tr("、", ", ").join(parts)


def plural(count: int, singular: str, plural_form: str | None = None) -> str:
    """英語の数と名詞（1 item / 2 items）。"""
    word = singular if count == 1 else (plural_form or singular + "s")
    return f"{count} {word}"
