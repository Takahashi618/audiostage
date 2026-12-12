"""小さな画面: 確認、数を選ぶ、文を読むだけの一覧。"""
from __future__ import annotations

from collections.abc import Callable, Iterable

from .i18n import Text, text, tr
from .menu import Menu, MenuItem
from .scene import KeyInput, Scene
from .speech import BRIEF


class Confirm(Menu):
    """「はい」と「いいえ」。いいえから始める。Esc はいいえと同じ。"""

    help_text = ("確かめる画面です", "A confirmation screen")

    def __init__(self, question: Text, on_yes: Callable[[], None],
                 on_no: Callable[[], None] | None = None,
                 yes_label: Text = ("はい", "Yes"), no_label: Text = ("いいえ", "No")) -> None:
        super().__init__(question, [
            MenuItem("yes", yes_label, self._yes),
            MenuItem("no", no_label, self._no),
        ], wrap=False)
        self.index = 1
        self._on_yes = on_yes
        self._on_no = on_no

    def _yes(self) -> None:
        self.app.pop()
        self._on_yes()

    def _no(self) -> None:
        self.app.pop()
        if self._on_no is not None:
            self._on_no()

    def on_back(self) -> None:
        self.play_ui("ui_cancel")
        self._no()


class Quantity(Scene):
    """数を選ぶ。左右で 1、上下で 10、Home で最小、End で最大、Enter で決める、Esc でやめる。"""

    help_text = ("数を選ぶ画面です", "A screen for choosing a number")

    def __init__(self, title: Text, minimum: int, maximum: int, on_done: Callable[[int], None],
                 value: int | None = None, unit: Text = "",
                 on_cancel: Callable[[], None] | None = None, big_step: int = 10) -> None:
        if minimum > maximum:
            raise ValueError("minimum > maximum")
        self.title = title
        self.minimum = minimum
        self.maximum = maximum
        self.value = minimum if value is None else min(max(value, minimum), maximum)
        self.unit = unit
        self.big_step = big_step
        self._on_done = on_done
        self._on_cancel = on_cancel

    def value_text(self) -> str:
        return f"{self.value}{text(self.unit)}"

    def _steps_line(self) -> str:
        r = self.app.key_reading
        return tr(f"{r('left')}と{r('right')}で 1、{r('up')}と{r('down')}で {self.big_step} 変わります",
                  f"{r('left')} and {r('right')} change it by 1, {r('up')} and {r('down')} by {self.big_step}")

    def on_enter(self) -> None:
        self.play_ui("ui_open")
        self.say(self.title_text)
        self.say(self.value_text())
        if self.verbosity != BRIEF:
            self.say(self._steps_line())

    def status_text(self) -> str:
        return f"{self.title_text}{tr('。', '. ')}{self.value_text()}"

    def keys_help(self) -> list[str]:
        r = self.app.key_reading
        lines = [self._steps_line()]
        if not self.app.describing_pad:       # パッドには無いキー
            lines.append(tr(f"{r('home')}で最小の {self.minimum}、{r('end')}で最大の {self.maximum} です",
                            f"{r('home')} goes to the minimum, {self.minimum}, and {r('end')} to the maximum, "
                            f"{self.maximum}"))
        lines.append(tr(f"{r('return')}で決め、{r('escape')}でやめます",
                        f"{r('return')} confirms, {r('escape')} cancels"))
        return lines

    def _set(self, value: int) -> None:
        value = min(max(value, self.minimum), self.maximum)
        if value == self.value:
            self.play_ui("ui_edge")
        else:
            self.value = value
            self.play_ui("ui_move")
        self.say(self.value_text())

    def on_action(self, action: str, inp: KeyInput) -> bool:
        step = {"left": -1, "right": 1, "down": -self.big_step, "up": self.big_step}.get(action)
        if step is not None:
            self._set(self.value + step)
        elif action == "home":
            self._set(self.minimum)
        elif action == "end":
            self._set(self.maximum)
        elif action == "confirm":
            self.play_ui("ui_confirm")
            self.app.pop()
            self._on_done(self.value)
        elif action == "back":
            self.play_ui("ui_cancel")
            self.app.pop()
            if self._on_cancel is not None:
                self._on_cancel()
        else:
            return False
        return True


class TextScreen(Menu):
    """説明や結果を、1 行 1 項目の一覧で読む。Esc で閉じる。

    button を渡すと、最後に「次の部分へ」「タイトルへ」のような項目を足す。その項目を選んでも、Esc でも閉じる。
    閉じたら（画面を pop してから）on_close を呼ぶ。on_close で次の画面へ移るときは reset か push を使う
    （pop の後なので、replace だと下の画面まで入れ替わる）。
    """

    help_text = ("文を読む画面です。上下で 1 行ずつ読みます", "A text screen. Up and down read one line at a time")

    def __init__(self, title: Text, lines: Iterable[Text], on_close: Callable[[], None] | None = None,
                 button: Text | None = None) -> None:
        items = [MenuItem(f"line{i}", line) for i, line in enumerate(lines)]
        if button is not None:
            items.append(MenuItem("close", button, on_select=self._close))
        super().__init__(title, items, wrap=False)
        self._on_close = on_close

    def _close(self) -> None:
        self.app.pop()
        if self._on_close is not None:
            self._on_close()

    def on_back(self) -> None:
        self.play_ui("ui_cancel")
        self._close()
