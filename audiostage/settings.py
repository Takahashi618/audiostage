"""設定の宣言、寛容な読み込み、安全な保存。

項目は Range（数）、Choice（選択肢）、Toggle（入と切）で宣言する。読み込むときは項目ごとに型と範囲を確かめ、
合わない項目だけ既定値にする（壊れていても起動する）。知らない項目は捨てる。
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import storage
from .i18n import Text, text, tr
from .pad import PAD_STYLES

log = logging.getLogger(__name__)


@dataclass
class Setting:
    """設定の項目の基底。

    label と help（と Choice の選択肢の名前、Toggle の入と切）は、文字列か (日本語, 英語) の組で書く。
    組は読むときに、そのときの言語の側を選ぶ（i18n.text）。
    """

    key: str
    label: Text
    default: Any
    #: F1 などで読む説明（無くてよい）
    help: Text = ""

    @property
    def label_text(self) -> str:
        return text(self.label)

    @property
    def help_text(self) -> str:
        return text(self.help)

    def coerce(self, value: Any) -> Any:
        """使える値に直して返す。直せなければ ValueError。"""
        raise NotImplementedError

    def display(self, value: Any) -> str:
        return str(value)

    def adjust(self, value: Any, step: int) -> Any:
        """左右のキーで 1 段動かした値。端ではそのまま返す。"""
        return value


@dataclass
class Range(Setting):
    minimum: float = 0
    maximum: float = 100
    step: float = 1
    unit: Text = ""

    def _is_int(self) -> bool:
        return all(float(v).is_integer() for v in (self.minimum, self.maximum, self.step, self.default))

    def coerce(self, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{self.key}: not a number")
        if value != value:  # NaN
            raise ValueError(f"{self.key}: NaN")
        value = min(max(value, self.minimum), self.maximum)
        steps = round((value - self.minimum) / self.step)
        value = min(self.minimum + steps * self.step, self.maximum)
        return int(round(value)) if self._is_int() else round(value, 6)

    def display(self, value: Any) -> str:
        return f"{value}{text(self.unit)}"

    def adjust(self, value: Any, step: int) -> Any:
        return self.coerce(value + step * self.step)


@dataclass
class Choice(Setting):
    #: (値, 表示名) の並び。表示名は文字列か (日本語, 英語) の組
    options: list[tuple[Any, Text]] = field(default_factory=list)

    def coerce(self, value: Any) -> Any:
        for v, _ in self.options:
            if v == value and type(v) is type(value):
                return v
        raise ValueError(f"{self.key}: {value!r} is not a choice")

    def display(self, value: Any) -> str:
        for v, name in self.options:
            if v == value:
                return text(name)
        return str(value)

    def index(self, value: Any) -> int:
        for i, (v, _) in enumerate(self.options):
            if v == value:
                return i
        return 0

    def adjust(self, value: Any, step: int) -> Any:
        i = min(max(self.index(value) + step, 0), len(self.options) - 1)
        return self.options[i][0]


@dataclass
class Toggle(Setting):
    on_label: Text = ("入", "On")
    off_label: Text = ("切", "Off")

    def coerce(self, value: Any) -> Any:
        if not isinstance(value, bool):
            raise ValueError(f"{self.key}: not a bool")
        return value

    def display(self, value: Any) -> str:
        return text(self.on_label if value else self.off_label)

    def adjust(self, value: Any, step: int) -> Any:
        return not value


#: 音の系統（キー、表示名）。全体の音量は "master"
VOLUME_CATEGORIES: list[tuple[str, Text]] = [
    ("master", ("全体の音量", "Master volume")),
    ("bgm", ("BGM の音量", "Music volume")),
    ("ambient", ("環境音の音量", "Ambience volume")),
    ("se", ("効果音の音量", "Sound effects volume")),
    ("ui", ("操作音の音量", "Interface sounds volume")),
]

#: 読み上げ中に BGM と環境音を下げる量（dB）。0 は下げない
DUCK_CHOICES: list[tuple[Any, Text]] = [(0, ("下げない", "Off")), (-6, ("少し", "A little")),
                                        (-12, ("ふつう", "Normal")), (-18, ("大きく", "A lot"))]

#: 言語の選択肢。どの言語になっていても見つけられるように、両方の言葉で書く
#: 言語の選択肢。日本語の側には英語の名前も添える（英語の人が日本語の画面から戻れるように）。
#: 英語の側の日本語は、日本語の名前の (日本語) だけ
LANGUAGE_CHOICES: list[tuple[Any, Text]] = [("auto", ("PC に合わせる (Auto)", "Same as the PC")),
                                            ("ja", ("日本語 (Japanese)", "Japanese (日本語)")),
                                            ("en", ("English (英語)", "English"))]


def volume_setting(key: str, label: Text, default: int = 100) -> Range:
    return Range(f"volume_{key}", label, default, minimum=0, maximum=150, step=5)


def base_settings() -> list[Setting]:
    """土台の項目。ゲームは自分の項目を後ろに足す。"""
    items: list[Setting] = [volume_setting(k, label) for k, label in VOLUME_CATEGORIES]
    items += [
        Choice("duck_db", ("読み上げ中に BGM と環境音を下げる", "Lower music and ambience while speaking"), -12,
               options=DUCK_CHOICES,
               help=("読み上げているあいだ、BGM と環境音を小さくします。下げないも選べます。",
                     "Makes the music and ambience quieter while speech is playing. You can also turn this off.")),
        Choice("verbosity", ("読み上げの詳しさ", "Speech detail"), "normal",
               options=[("full", ("詳しく", "Full")), ("normal", ("ふつう", "Normal")), ("brief", ("短く", "Brief"))],
               help=("詳しくは、ゲームが足す文（歩いたときの距離など）も読みます。短くは、画面の説明を省きます。",
                     "Full also speaks the extra lines a game adds, such as distances while walking. "
                     "Brief leaves out the screen descriptions.")),
        Choice("menu_position", ("何件中何件目かを読む", "Speak the position in menus"), "open",
               options=[("always", ("いつも", "Always")), ("open", ("開いたときだけ", "Only when opened")),
                        ("never", ("読まない", "Never"))],
               help=("メニューで「5 件中 2 件目」を読むかを選びます。開いたときだけは、メニューを開いたときと戻ったときに読みます。"
                     "エフ 3 では、どれを選んでもいつも読みます。",
                     "Chooses whether menus say \"2 of 5\". Only when opened speaks it when a menu opens "
                     "and when you return to it. F3 always speaks it, whichever you choose.")),
        Choice("speech_rate", ("読み上げの速さ", "Speech rate"), "normal",
               options=[("slow", ("ゆっくり", "Slow")), ("normal", ("ふつう", "Normal")), ("fast", ("はやい", "Fast"))],
               help=("読み上げ中かが分からない読み上げ（NVDA など）で、音を下げる長さの見積もりに使います。"
                     "スクリーンリーダーの速さそのものは変わりません。",
                     "Used to estimate how long to lower the sound with screen readers that cannot report "
                     "whether they are speaking, such as NVDA. It does not change the screen reader's own rate.")),
        Choice("pad_names", ("ゲームパッドのボタンの呼び方", "Gamepad button names"), "xbox", options=PAD_STYLES,
               help=("説明やキーの割り当てで、パッドのボタンをどの名前で読むかを選びます。Xbox の名前はエー、ビー。"
                     "PlayStation の名前はバツ、マル。どちらでも、下のボタンで決め、右のボタンで戻ります。",
                     "Chooses which names are used for gamepad buttons in help and key settings. "
                     "Xbox names are A and B. PlayStation names are Cross and Circle. Either way, "
                     "the bottom button confirms and the right button goes back.")),
        Toggle("pad_rumble", ("ゲームパッドの振動", "Gamepad vibration"), True,
               help=("ゲームが振動を使うときに、パッドを震わせます。",
                     "Lets the gamepad vibrate when the game uses vibration.")),
        Choice("key_help", ("キーの説明", "Keys in help"), "auto",
               options=[("auto", ("パッドをつないだらパッドのボタン", "Gamepad buttons while a gamepad is connected")),
                        ("keyboard", ("いつもキーボードのキー", "Always keyboard keys"))],
               help=("エフ 1 の説明などで、キーをどちらで読むかを選びます。パッドをつないだらパッドのボタンにすると、"
                     "ゲームパッドをつないでいる間はパッドのボタンで読み、外すとキーボードのキーに戻ります。",
                     "Chooses how keys are named in F1 help and elsewhere. With gamepad buttons, "
                     "help names the gamepad buttons while a gamepad is connected, "
                     "and goes back to keyboard keys when it is disconnected.")),
        Choice("language", ("言語 (Language)", "Language"), "auto", options=LANGUAGE_CHOICES,
               help=("読み上げる言葉を選びます。次に起動したときから変わります。PC に合わせるは、"
                     "Windows の表示言語が日本語なら日本語、それ以外なら英語です。",
                     "Chooses the language for speech. It takes effect the next time you start. "
                     "Same as the PC uses Japanese when the Windows display language is Japanese, "
                     "and English otherwise.")),
    ]
    return items


class Settings:
    """設定の値。宣言の順に並ぶ。"""

    def __init__(self, items: Iterable[Setting], path: Path | None = None) -> None:
        self.items: list[Setting] = list(items)
        self._by_key = {s.key: s for s in self.items}
        if len(self._by_key) != len(self.items):
            raise ValueError("duplicate setting keys")
        self.values: dict[str, Any] = {s.key: s.coerce(s.default) for s in self.items}
        self.path = Path(path) if path is not None else None
        self._listeners: list[Callable[[str, Any], None]] = []
        #: 最後の load で、ファイルが壊れていたとき: "backup"（控えから読んだ）か "defaults"（既定で始めた）
        self.recovered: str | None = None

    def item(self, key: str) -> Setting:
        return self._by_key[key]

    def __contains__(self, key: str) -> bool:
        return key in self._by_key

    def get(self, key: str) -> Any:
        return self.values[key]

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    def on_change(self, listener: Callable[[str, Any], None]) -> None:
        """値が変わったときに (キー, 新しい値) で呼ぶ関数を足す。"""
        self._listeners.append(listener)

    def set(self, key: str, value: Any) -> Any:
        """値を変える。直せない値なら ValueError。変えた後の値を返す。"""
        value = self._by_key[key].coerce(value)
        if self.values[key] != value or type(self.values[key]) is not type(value):
            self.values[key] = value
            for listener in list(self._listeners):
                listener(key, value)
        return value

    def adjust(self, key: str, step: int) -> Any:
        return self.set(key, self._by_key[key].adjust(self.values[key], step))

    def display(self, key: str) -> str:
        return self._by_key[key].display(self.values[key])

    def line(self, key: str) -> str:
        """「BGM の音量、80」の形。"""
        return f"{self._by_key[key].label_text}{tr('、', ', ')}{self.display(key)}"

    def apply_all(self) -> None:
        """全部の項目について、変わった知らせを出す（起動したときに音と読み上げへ反映するため）。"""
        for key, value in self.values.items():
            for listener in list(self._listeners):
                listener(key, value)

    # --- 読み書き ---

    def load(self, path: Path | None = None) -> list[str]:
        """読み込む。合わない項目は既定値のまま。直した項目と問題を、ログ用の短い文の並びで返す。"""
        path = Path(path) if path is not None else self.path
        if path is None:
            raise ValueError("no settings path")
        self.path = path
        loaded = storage.read_json(path, check=lambda d: isinstance(d, dict))
        problems: list[str] = []
        self.recovered = None
        if loaded.source == "backup":
            self.recovered = "backup"
            problems.append(f"main file unreadable ({loaded.problem}); used backup")
        elif not loaded.found:
            if loaded.problem:
                self.recovered = "defaults"
                problems.append(f"unreadable ({loaded.problem}); using defaults")
            return problems
        data: dict = loaded.data
        for key, raw in data.items():
            item = self._by_key.get(key)
            if item is None:
                problems.append(f"unknown key {key} dropped")
                continue
            try:
                self.values[key] = item.coerce(raw)
                if self.values[key] != raw:
                    problems.append(f"{key} adjusted")
            except ValueError:
                problems.append(f"{key} reset to default")
        for p in problems:
            log.warning("settings %s: %s", path.name, p)
        return problems

    def save(self, path: Path | None = None) -> bool:
        """安全に書く。書けなければログに書いて False（落ちない）。"""
        path = Path(path) if path is not None else self.path
        if path is None:
            raise ValueError("no settings path")
        try:
            storage.write_json(path, self.values)
            return True
        except OSError as e:
            log.error("settings save failed: %s: %s", type(e).__name__, e)
            return False
