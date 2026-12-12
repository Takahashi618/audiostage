"""場面の型と、キーの入力。

場面はキーを KeyInput で受け取る。action は「動作の名前」（固定のキーなら "up"、"confirm"、"back" など。
割り当てたキーなら KeyMap の動作の名前）。割り当ての無いキーは action が None で、key に pygame の名前が入る。
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .i18n import Text, text, tr
from .keys import FIXED_KEYS, KeyMap

if TYPE_CHECKING:
    from .app import App

MODIFIER_KEYS = frozenset({
    "left shift", "right shift", "left ctrl", "right ctrl", "left alt", "right alt",
    "left meta", "right meta", "left gui", "right gui",
})


@dataclass(frozen=True)
class KeyInput:
    #: pygame の名前（"f1"、"a"、"return"）
    key: str
    #: 押していた修飾キー（"shift"、"ctrl"、"alt"）
    mods: frozenset = field(default_factory=frozenset)
    #: 動作の名前。無ければ None
    action: str | None = None
    #: 押し続けて自動でくり返した入力か
    repeat: bool = False

    @property
    def combo(self) -> str:
        """修飾キーを含めた名前（"shift+f2"、"ctrl+a"）。"""
        prefix = "".join(f"{m}+" for m in ("ctrl", "alt", "shift") if m in self.mods)
        return prefix + self.key

    @property
    def is_modifier(self) -> bool:
        return self.key in MODIFIER_KEYS


def make_input(key: str, mods: Iterable[str] = (), keymap: KeyMap | None = None,
               repeat: bool = False) -> KeyInput:
    """キーの名前と修飾キーから KeyInput を作る。固定のキーが先、次に割り当て。"""
    mods = frozenset(mods)
    action = None
    if not mods & {"ctrl", "alt"}:
        action = FIXED_KEYS.get(key)
        if action is None and keymap is not None:
            combo = ("shift+" if "shift" in mods else "") + key
            action = keymap.action_for(combo)
    return KeyInput(key, mods, action, repeat)


def parse_combo(text: str, keymap: KeyMap | None = None) -> KeyInput:
    """"shift+f2" のような書き方から KeyInput を作る（テスト用）。"""
    parts = text.split("+")
    key = parts[-1]
    if text.endswith("++"):          # "shift++" のような書き方はしない
        raise ValueError(text)
    return make_input(key, parts[:-1], keymap)


class Scene:
    """場面の基底。"""

    #: 読み上げる画面の名前（文字列か (日本語, 英語) の組）
    title: Text = ""
    #: F1 で読む説明（何をする所か）。文字列か (日本語, 英語) の組
    help_text: Text = ""
    #: True なら、この場面が上にある間は下の場面の update を止める
    pauses_world: bool = True
    #: True なら、どの画面でも効くキー（F1 など）を App が取らずに、この場面へ渡す（キーの割り当ての画面）
    captures_keys: bool = False
    #: パッドの上下左右のうち、この場面で使わない向きに置く動作（例 {"left": "read_jokers"}）。
    #: パッドの十字キーと左スティックだけを置き換え、キーボードの矢印は変えない。押し続けてもくり返さない。
    #: パッドで説明するときは、その動作を「左」と読む
    pad_directions: dict[str, str] = {}

    app: "App"

    # --- App から呼ばれる ---

    def on_enter(self) -> None:
        """入ったとき。"""
        if self.title:
            self.say(self.title_text)

    def on_resume(self) -> None:
        """上の場面が閉じて戻ったとき。"""
        if self.title:
            self.say(self.title_text)

    def on_leave(self) -> None:
        """出るとき（閉じるとき）。"""

    def handle(self, inp: KeyInput) -> bool:
        """キーを処理したら True。"""
        if inp.action is not None and self.on_action(inp.action, inp):
            return True
        return self.on_key(inp)

    def on_action(self, action: str, inp: KeyInput) -> bool:
        if action == "back":
            self.on_back()
            return True
        return False

    def on_key(self, inp: KeyInput) -> bool:
        return False

    def on_back(self) -> None:
        self.app.back()

    def update(self, dt: float) -> None:
        """毎フレーム（時間で進む遊び）。"""

    def status_text(self) -> str:
        """F3 で読む、いまの状況。"""
        return self.title_text

    def keys_help(self) -> list[str]:
        """F1 で読む、この画面のキー。"""
        return [self.back_help()]

    def back_help(self) -> str:
        """戻るキーの説明。一番下の場面なら、終わり方を言う。"""
        r = self.app.key_reading("escape")
        if self.app.stack and self.app.stack[0] is self:
            return tr(f"{r}を 2 回押すと終わります", f"Press {r} twice to quit")
        return tr(f"{r}で戻ります", f"{r} goes back")

    # --- 場面から使う ---

    @property
    def title_text(self) -> str:
        """画面の名前を、いまの言語で。"""
        return text(self.title)

    @property
    def help_text_now(self) -> str:
        """F1 の説明を、いまの言語で（キーの名前の {return} などは、まだ置き換えていない）。"""
        return text(self.help_text)

    def say(self, text: str, polite: bool = False) -> None:
        self.app.speech.say(text, polite)

    def play_ui(self, name: str) -> None:
        self.app.audio.play_ui(name)

    @property
    def verbosity(self) -> str:
        return self.app.speech.verbosity
