"""動作とキーの対応、割り当ての変更、キーの読み仮名。

キーは pygame を知らない名前で表す（pygame.key.name と同じ小文字の名前。例 "f1"、"a"、"space"、"return"）。
Shift との組み合わせは "shift+f2" と書く。1 つの動作に 1 つのキー。

ゲームパッドのボタンは "pad:x" のように書く（名前は pad.py）。動作ごとに、キーとは別にボタンを 1 つ持てる（無くてもよい）。
十字キーと左スティック、"pad:a"（決める）、"pad:b"（戻る）は固定。読み方は設定の「ボタンの呼び方」（KeyMap.pad_style）で変わる。

- 使用中のキーを選ぶと入れ替える（どの動作からもキーが無くならない）
- 割り当てないキー: F10 と F12（Windows と PC-Talker が先に取る）、移動と決定と戻るのキー（固定）、
  修飾キーだけ、Insert（NVDA の修飾キー）、テンキーの / * - +（スクリーンリーダーがマウスの操作に使う）、
  Ctrl と Alt との組み合わせ（Ctrl は PC-Talker の読み上げ停止）
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from . import storage
from .i18n import Text, text, tr
from .pad import is_known, is_pad_key, pad_reading

log = logging.getLogger(__name__)

#: 割り当てを変えられない、移動と決定と戻るのキー
FIXED_KEYS: dict[str, str] = {
    "up": "up", "down": "down", "left": "left", "right": "right",
    "home": "home", "end": "end", "page up": "page_up", "page down": "page_down",
    "return": "confirm", "enter": "confirm",
    "escape": "back", "backspace": "back",
    "pad:up": "up", "pad:down": "down", "pad:left": "left", "pad:right": "right",
    "pad:a": "confirm", "pad:b": "back",
}

_NUMPAD_SIGN: Text = ("テンキーの記号は スクリーンリーダーが使います", "Screen readers use the numpad symbols")
_SHIFT_ONLY: Text = ("Shift だけには割り当てません", "Shift alone cannot be assigned")
_CTRL_ONLY: Text = ("Ctrl だけには割り当てません", "Ctrl alone cannot be assigned")
_ALT_ONLY: Text = ("Alt だけには割り当てません", "Alt alone cannot be assigned")
_WINDOWS_KEY: Text = ("Windows キーには割り当てません", "The Windows key cannot be assigned")

#: 割り当てないキーと、その理由（利用者に読む。(日本語, 英語) の組）
FORBIDDEN_KEYS: dict[str, Text] = {
    "f10": ("F10 は Windows が先に使います", "Windows uses F10 first"),
    "f12": ("F12 は PC-Talker が先に使います", "PC-Talker uses F12 first"),
    "insert": ("Insert は スクリーンリーダーが使います", "Screen readers use Insert"),
    "[/]": _NUMPAD_SIGN, "[*]": _NUMPAD_SIGN, "[-]": _NUMPAD_SIGN, "[+]": _NUMPAD_SIGN,
    "left shift": _SHIFT_ONLY, "right shift": _SHIFT_ONLY,
    "left ctrl": _CTRL_ONLY, "right ctrl": _CTRL_ONLY,
    "left alt": _ALT_ONLY, "right alt": _ALT_ONLY,
    "left meta": _WINDOWS_KEY, "right meta": _WINDOWS_KEY, "left gui": _WINDOWS_KEY, "right gui": _WINDOWS_KEY,
    "caps lock": ("Caps Lock には割り当てません", "Caps Lock cannot be assigned"),
    "numlock": ("Num Lock には割り当てません", "Num Lock cannot be assigned"),
    "print screen": ("Print Screen には割り当てません", "Print Screen cannot be assigned"),
}

#: 英字の読み（日本語の読み上げで英字 1 文字が読まれにくいため、カタカナで書く。英語は大文字）
_LETTERS = {
    "a": "エー", "b": "ビー", "c": "シー", "d": "ディー", "e": "イー", "f": "エフ", "g": "ジー",
    "h": "エイチ", "i": "アイ", "j": "ジェー", "k": "ケー", "l": "エル", "m": "エム", "n": "エヌ",
    "o": "オー", "p": "ピー", "q": "キュー", "r": "アール", "s": "エス", "t": "ティー", "u": "ユー",
    "v": "ブイ", "w": "ダブリュー", "x": "エックス", "y": "ワイ", "z": "ゼット",
}

_NAMED: dict[str, Text] = {
    "space": ("スペース", "Space"), "return": ("エンター", "Enter"), "enter": ("テンキーのエンター", "Numpad Enter"),
    "escape": ("エスケープ", "Escape"), "backspace": ("バックスペース", "Backspace"), "tab": ("タブ", "Tab"),
    "delete": ("デリート", "Delete"), "insert": ("インサート", "Insert"),
    "up": ("上", "Up"), "down": ("下", "Down"), "left": ("左", "Left"), "right": ("右", "Right"),
    "home": ("ホーム", "Home"), "end": ("エンド", "End"),
    "page up": ("ページアップ", "Page Up"), "page down": ("ページダウン", "Page Down"),
    ",": ("カンマ", "Comma"), ".": ("ピリオド", "Period"), "/": ("スラッシュ", "Slash"),
    ";": ("セミコロン", "Semicolon"), ":": ("コロン", "Colon"), "-": ("マイナス", "Minus"),
    "^": ("キャレット", "Caret"), "@": ("アットマーク", "At sign"),
    "[": ("左の角かっこ", "Left bracket"), "]": ("右の角かっこ", "Right bracket"),
    "\\": ("円記号", "Yen sign"),
}


def _named(key: str) -> str:
    found = _NAMED.get(key)
    return key if found is None else text(found)


def key_reading(key: str, pad_style: str = "xbox") -> str:
    """キーの読み方（「エフ 5」「シフト + エフ 2」「エル」）。パッドのボタンは pad_style の呼び方（「エー」「バツ」）。"""
    if is_pad_key(key):
        return pad_reading(key, pad_style)
    if key.startswith("shift+"):
        return tr("シフト + ", "Shift + ") + key_reading(key[len("shift+"):])
    if key in _LETTERS:
        return tr(_LETTERS[key], key.upper())
    if len(key) >= 2 and key[0] == "f" and key[1:].isdigit():
        return tr(f"エフ {key[1:]}", f"F{key[1:]}")
    if key.isdigit():
        return key
    if key.startswith("[") and key.endswith("]") and len(key) >= 3:
        inner = key[1:-1]
        return tr("テンキーの ", "Numpad ") + (inner if inner.isdigit() else _named(inner))
    return _named(key)


def bind_problem(key: str, pad_style: str = "xbox") -> str | None:
    """割り当てられないキーなら理由を返す。割り当てられれば None。"""
    if is_pad_key(key):
        if not is_known(key):
            return tr("このボタンには割り当てません", "This button cannot be assigned")
        if key in FIXED_KEYS:
            name = pad_reading(key, pad_style)
            return tr(f"{name} は 移動と決定と戻るに使います", f"{name} is used to move, confirm and go back")
        return None
    base = key[len("shift+"):] if key.startswith("shift+") else key
    if not base or base.startswith(("ctrl+", "alt+", "shift+")):
        return tr("Ctrl と Alt との組み合わせには割り当てません", "Combinations with Ctrl and Alt cannot be assigned")
    if base in FIXED_KEYS:
        name = key_reading(base)
        return tr(f"{name} は 移動と決定と戻るに使います", f"{name} is used to move, confirm and go back")
    if base in FORBIDDEN_KEYS:
        return text(FORBIDDEN_KEYS[base])
    return None


_GENERAL: Text = ("全体", "General")


@dataclass
class Action:
    """割り当てを変えられる動作。label と group は、文字列か (日本語, 英語) の組。"""

    name: str
    label: Text
    key: str
    #: 一覧で分けて並べる見出し（"全体" か "遊ぶ" など）
    group: Text = ("遊ぶ", "Play")
    #: ゲームパッドのボタン（"pad:x" など）。無ければ None
    pad: str | None = None

    @property
    def label_text(self) -> str:
        """動作の名前を、いまの言語で。"""
        return text(self.label)


def base_actions() -> list[Action]:
    """どの画面でも効く、土台の動作。"""
    return [
        Action("help", ("この画面の説明", "Help for this screen"), "f1", _GENERAL, pad="pad:back"),
        Action("repeat", ("直前の文をもう一度", "Repeat the last message"), "f2", _GENERAL, pad="pad:ls"),
        Action("repeat_older", ("さらに前の文", "Earlier messages"), "shift+f2", _GENERAL),
        Action("status", ("いまの状況", "Current status"), "f3", _GENERAL, pad="pad:rs"),
    ]


def noise_mark_action(key: str = "f11") -> Action:
    """ノイズの印を付ける動作（ゲームが actions に足すと、どの画面でも効く）。押すと、直前の音の記録をログに残す。"""
    return Action("mark_noise", ("ノイズの印を付ける", "Mark a noise"), key, _GENERAL)


class KeyMap:
    def __init__(self, actions: Iterable[Action], path: Path | None = None) -> None:
        self.actions: list[Action] = list(actions)
        self._defaults = {a.name: a.key for a in self.actions}
        if len(self._defaults) != len(self.actions):
            raise ValueError("duplicate action names")
        for a in self.actions:
            problem = bind_problem(a.key)
            if problem:
                raise ValueError(f"default key for {a.name} cannot be bound: {problem}")
        if len(set(self._defaults.values())) != len(self.actions):
            raise ValueError("two actions share a default key")
        self._pad_defaults: dict[str, str | None] = {a.name: a.pad for a in self.actions}
        for a in self.actions:
            if a.pad is not None and (not is_pad_key(a.pad) or bind_problem(a.pad)):
                raise ValueError(f"default pad button for {a.name} cannot be bound: {a.pad}")
        used = [b for b in self._pad_defaults.values() if b is not None]
        if len(set(used)) != len(used):
            raise ValueError("two actions share a default pad button")
        self._keys: dict[str, str] = dict(self._defaults)
        self._pads: dict[str, str | None] = dict(self._pad_defaults)
        #: パッドのボタンの呼び方（"xbox" か "playstation"）。App が設定から入れる
        self.pad_style = "xbox"
        self.path = Path(path) if path is not None else None
        #: 最後の load で、ファイルが壊れていたとき: "backup"（控えから読んだ）か "defaults"（既定で始めた）
        self.recovered: str | None = None

    def action(self, name: str) -> Action:
        for a in self.actions:
            if a.name == name:
                return a
        raise KeyError(name)

    def key_for(self, name: str) -> str:
        return self._keys[name]

    def reading_for(self, name: str) -> str:
        """文の中で使うキーの読み（「エフ 1」）。キー名を決め打ちで書かないため。"""
        return key_reading(self._keys[name])

    def pad_for(self, name: str) -> str | None:
        """動作のパッドのボタン（"pad:x"）。無ければ None。"""
        return self._pads[name]

    def pad_reading_for(self, name: str) -> str | None:
        """動作のパッドのボタンの読み（「エックス」）。無ければ None。"""
        button = self._pads[name]
        return None if button is None else pad_reading(button, self.pad_style)

    def action_for(self, key: str) -> str | None:
        table = self._pads if is_pad_key(key) else self._keys
        for name, k in table.items():
            if k == key:
                return name
        return None

    def bind(self, name: str, key: str) -> str | None:
        """name の動作に key を割り当てる。使用中なら入れ替え、入れ替えた相手の名前を返す。

        割り当てられないキーなら ValueError（str(e) は利用者に読む理由）。
        """
        if name not in self._keys:
            raise KeyError(name)
        problem = bind_problem(key, self.pad_style)
        if problem:
            raise ValueError(problem)
        other = self.action_for(key)
        if other == name:
            return None
        table = self._pads if is_pad_key(key) else self._keys
        if other is not None:
            table[other] = table[name]
        table[name] = key
        return other

    def reset(self) -> None:
        self._keys = dict(self._defaults)
        self._pads = dict(self._pad_defaults)

    def is_default(self) -> bool:
        return self._keys == self._defaults and self._pads == self._pad_defaults

    def load(self, path: Path | None = None) -> list[str]:
        """読み込む。合わない項目は既定。同じキーが 2 つの動作にあれば全部を既定に戻す。問題の並びを返す。"""
        path = Path(path) if path is not None else self.path
        if path is None:
            raise ValueError("no keymap path")
        self.path = path
        loaded = storage.read_json(path, check=lambda d: isinstance(d, dict))
        problems: list[str] = []
        self.recovered = None
        if not loaded.found:
            if loaded.problem:
                self.recovered = "defaults"
                problems.append(f"unreadable ({loaded.problem}); using defaults")
            return problems
        if loaded.source == "backup":
            self.recovered = "backup"
            problems.append("main file unreadable; used backup")
        data = loaded.data
        pad_data: dict = {}
        if set(data) == {"keys", "pad"} and isinstance(data["keys"], dict) and isinstance(data["pad"], dict):
            data, pad_data = data["keys"], data["pad"]   # パッドを足した後の形。前の形（動作とキーだけ）も読む
        pads = dict(self._pad_defaults)
        for name, button in pad_data.items():
            if name not in pads:
                problems.append(f"unknown action {name} dropped (pad)")
            elif button is not None and (not isinstance(button, str) or not is_pad_key(button) or bind_problem(button)):
                problems.append(f"{name} pad reset to default")
            else:
                pads[name] = button
        used = [b for b in pads.values() if b is not None]
        if len(set(used)) != len(used):
            problems.append("duplicate pad buttons; all pad buttons reset to defaults")
            pads = dict(self._pad_defaults)
        self._pads = pads
        keys = dict(self._defaults)
        for name, key in data.items():
            if name not in keys:
                problems.append(f"unknown action {name} dropped")
                continue
            if not isinstance(key, str) or is_pad_key(key) or bind_problem(key):
                problems.append(f"{name} reset to default")
                continue
            keys[name] = key
        if len(set(keys.values())) != len(keys):
            problems.append("duplicate keys; all reset to defaults")
            keys = dict(self._defaults)
        self._keys = keys
        for p in problems:
            log.warning("keymap %s: %s", path.name, p)
        return problems

    def save(self, path: Path | None = None) -> bool:
        path = Path(path) if path is not None else self.path
        if path is None:
            raise ValueError("no keymap path")
        try:
            storage.write_json(path, {"keys": self._keys, "pad": self._pads})
            return True
        except OSError as e:
            log.error("keymap save failed: %s: %s", type(e).__name__, e)
            return False
