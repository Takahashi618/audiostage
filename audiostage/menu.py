"""読み上げるメニュー。

- 上下で移動（端で回るかは選べる。回ったときと端で止まったときは ui_edge）、Home と End、PageUp と PageDown で 10 件
- 押し続けたとき（くり返しの入力）は回らず端で止まり、ui_edge を 1 回だけ鳴らす（行き過ぎて最初に戻らないように）
- Enter と Space で決める、Esc と Backspace で戻る、左右で値を変える（値を変える項目だけ）
- 数字の 1〜9 で、その番号の項目へ移る（決めはしない。押し間違いで進まないように）
- 開いたとき「画面の名前。説明。項目名、9 件中 3 件目」。動いたときは項目名。
  「9 件中 3 件目」を読むかは設定 menu_position で選ぶ（いつも、開いたときだけ、読まない）。F3 ではいつも読む
- 選べない項目にも乗り、「選べません」と読む。Enter で理由を読む
- 項目に乗ったときの音は land_sound で決める（ゲームが上書きできる。札に乗ったらその札の音、など）
- 項目は位置でなく名前（key）で指す
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .i18n import Text, text, tr
from .scene import KeyInput, Scene
from .speech import BRIEF

PAGE = 10
#: 「9 件中 3 件目」を読むか（設定 menu_position の値）
POSITION_ALWAYS, POSITION_OPEN, POSITION_NEVER = "always", "open", "never"


@dataclass
class MenuItem:
    """メニューの項目。label と disabled_reason は、文字列、(日本語, 英語) の組、文字列を返す関数のどれか。"""

    key: str
    label: Text | Callable[[], str]
    on_select: Callable[[], None] | None = None
    #: 左右のキーで呼ぶ（-1 か +1）。値を変える項目だけ
    on_adjust: Callable[[int], None] | None = None
    enabled: bool | Callable[[], bool] = True
    disabled_reason: Text | Callable[[], str] = ("いまは選べません", "Not available now")

    def text(self) -> str:
        return self.label() if callable(self.label) else text(self.label)

    def is_enabled(self) -> bool:
        return self.enabled() if callable(self.enabled) else bool(self.enabled)

    def reason(self) -> str:
        return self.disabled_reason() if callable(self.disabled_reason) else text(self.disabled_reason)


class Menu(Scene):
    """title、intro、help_text は、文字列か (日本語, 英語) の組。"""

    def __init__(self, title: Text = "", items: Iterable[MenuItem] = (), intro: Text = "",
                 wrap: bool = True, help_text: Text = "",
                 on_back: Callable[[], None] | None = None) -> None:
        self.title = title
        self.intro = intro
        self.wrap = wrap
        if help_text:
            self.help_text = help_text
        self._on_back = on_back
        self.items: list[MenuItem] = list(items)
        self.index = 0
        #: 押し続けて端で止まり、ui_edge を鳴らした後（離すまで黙る）
        self._held_at_edge = False

    # --- 項目 ---

    @property
    def current(self) -> MenuItem | None:
        if not self.items:
            return None
        return self.items[self.index]

    def find(self, key: str) -> int | None:
        for i, item in enumerate(self.items):
            if item.key == key:
                return i
        return None

    def select_key(self, key: str) -> bool:
        i = self.find(key)
        if i is None:
            return False
        self.index = i
        return True

    def set_items(self, items: Iterable[MenuItem]) -> None:
        """項目を入れ替える。選んでいた項目は名前で残す（無くなっていれば同じ位置か最後）。"""
        keep = self.current.key if self.current else None
        old = self.index
        self.items = list(items)
        if keep is None or not self.select_key(keep):
            self.index = min(old, max(len(self.items) - 1, 0))

    def position_mode(self) -> str:
        """設定 menu_position の値（その設定が無い App なら「開いたときだけ」）。"""
        values = getattr(getattr(self.app, "settings", None), "values", {})
        return values.get("menu_position", POSITION_OPEN)

    def item_line(self, item: MenuItem | None = None, position: bool = True) -> str:
        item = item or self.current
        if item is None:
            return tr("項目がありません", "No items")
        line = item.text()
        if not item.is_enabled():
            line += tr("、選べません", ", not available")
        if position:
            n, i = len(self.items), self.items.index(item) + 1
            line += tr(f"、{n} 件中 {i} 件目", f", {i} of {n}")
        return line

    # --- 入ったとき ---

    def on_enter(self) -> None:
        self.play_ui("ui_open")
        self._announce()

    def on_resume(self) -> None:
        self._announce(intro=False)

    def _announce(self, intro: bool = True) -> None:
        if self.title:
            self.say(self.title_text)
        if intro and self.intro and self.verbosity != BRIEF:
            self.say(self.app.fill_keys(text(self.intro)))
        self.say(self.item_line(position=self.position_mode() != POSITION_NEVER))

    def _moved_line(self) -> str:
        """動いたときに読む行。位置は「いつも」のときだけ。"""
        return self.item_line(position=self.position_mode() == POSITION_ALWAYS)

    def status_text(self) -> str:
        return f"{self.title_text}{tr('。', '. ')}{self.item_line()}" if self.title else self.item_line()

    def keys_help(self) -> list[str]:
        r = self.app.key_reading
        lines = [tr(f"{r('up')}と{r('down')}で選び、{r('return')}で決めます",
                    f"{r('up')} and {r('down')} choose, {r('return')} confirms")]
        if any(item.on_adjust for item in self.items):
            lines.append(tr(f"{r('left')}と{r('right')}で値を変えます", f"{r('left')} and {r('right')} change the value"))
        if not self.app.describing_pad:       # パッドには無いキー
            lines.append(tr(f"{r('home')}と{r('end')}で最初と最後、数字で何番目かへ移ります",
                            f"{r('home')} and {r('end')} go to the first and last, and number keys jump to that item"))
        lines.append(self.back_help())
        return lines

    # --- キー ---

    def on_action(self, action: str, inp: KeyInput) -> bool:
        if not inp.repeat:
            self._held_at_edge = False
        if action == "up":
            self.move(-1, held=inp.repeat)
        elif action == "down":
            self.move(1, held=inp.repeat)
        elif action == "home":
            self.move_to(0)
        elif action == "end":
            self.move_to(len(self.items) - 1)
        elif action == "page_up":
            self.move(-PAGE, page=True, held=inp.repeat)
        elif action == "page_down":
            self.move(PAGE, page=True, held=inp.repeat)
        elif action == "confirm":
            self.choose()
        elif action in ("left", "right"):
            self.adjust(-1 if action == "left" else 1)
        elif action == "back":
            self.on_back()
        else:
            return False
        return True

    def on_key(self, inp: KeyInput) -> bool:
        if inp.mods & {"ctrl", "alt"}:
            return False
        if inp.key == "space":
            self.choose()
            return True
        if len(inp.key) == 1 and inp.key in "123456789" or inp.key in {f"[{n}]" for n in "123456789"}:
            n = int(inp.key.strip("[]"))
            if n > len(self.items):
                self.play_ui("ui_edge")
                self.say(tr(f"{n} 番目の項目はありません", f"There is no item {n}"))
            else:
                self._land(n - 1)
            return True
        return False

    def on_back(self) -> None:
        if self._on_back is not None:
            self._on_back()
        else:
            self.app.back()

    # --- 動き ---

    def _land(self, index: int, wrapped: bool = False) -> None:
        self.index = index
        self.land_sound(self.current, wrapped)
        self.say(self._moved_line())

    def land_sound(self, item: MenuItem | None, wrapped: bool) -> None:
        """項目に乗ったときの音。既定は ui_move、端から回ったときは ui_edge。

        ゲームが上書きしてよい（どの動き方で乗っても呼ぶ: 上下、回る、Home と End、PageUp と PageDown、数字）。
        回ったことを知らせる ui_edge は、上書きしても鳴らすとよい。
        """
        self.play_ui("ui_edge" if wrapped else "ui_move")

    def move(self, delta: int, page: bool = False, held: bool = False) -> None:
        """delta だけ動く。held は押し続けたときのくり返しの入力（回らずに端で止まる）。"""
        if not self.items:
            self.play_ui("ui_edge")
            self.say(tr("項目がありません", "No items"))
            return
        n = len(self.items)
        target = self.index + delta
        if 0 <= target < n:
            self._land(target)
            return
        if page:
            target = 0 if delta < 0 else n - 1
            if target != self.index:
                self._land(target)
                return
        elif self.wrap and n > 1 and not held:
            self._land(target % n, wrapped=True)
            return
        if held:
            # 押し続けて端に着いた: ui_edge を 1 回だけ鳴らし、離すまで黙る（いま読んだ項目を読み直さない）
            if not self._held_at_edge:
                self._held_at_edge = True
                self.play_ui("ui_edge")
            return
        # 端で止まる: 同じ項目をもう一度読む
        self.play_ui("ui_edge")
        self.say(self._moved_line())

    def move_to(self, index: int) -> None:
        if not self.items:
            self.play_ui("ui_edge")
            self.say(tr("項目がありません", "No items"))
            return
        if index == self.index:
            self.play_ui("ui_edge")
            self.say(self._moved_line())
            return
        self._land(index)

    def choose(self) -> None:
        item = self.current
        if item is None:
            self.play_ui("ui_edge")
            self.say(tr("項目がありません", "No items"))
            return
        if not item.is_enabled():
            self.play_ui("ui_error")
            self.say(item.reason())
            return
        if item.on_select is None:
            # 決める動作の無い項目（文を読むだけの行など）は、黙らずに読み直す
            if item.on_adjust is not None:
                left, right = self.app.key_reading('left'), self.app.key_reading('right')
                self.say(tr(f"{left}と{right}で変えます", f"{left} and {right} change it"))
            else:
                self.say(self.item_line(position=False))
            return
        self.play_ui("ui_confirm")
        item.on_select()

    def adjust(self, step: int) -> None:
        item = self.current
        if item is None or item.on_adjust is None:
            return
        if not item.is_enabled():
            self.play_ui("ui_error")
            self.say(item.reason())
            return
        item.on_adjust(step)
