"""土台が用意する画面: 設定、キーの割り当て、セーブ枠。"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import i18n
from .dialogs import Confirm
from .i18n import Text, text, tr
from .keys import key_reading
from .pad import DIRECTIONS, is_pad_key, pad_reading
from .menu import Menu, MenuItem
from .saves import BROKEN, EMPTY, NEWER, LoadedSave, SaveError, SlotInfo
from .scene import KeyInput, Scene
from .settings import Choice, Range, Toggle

#: 音量の項目のキーから、見本を鳴らす系統へ
_VOLUME_PREFIX = "volume_"


class SettingsScreen(Menu):
    """設定の宣言から作るメニュー。左右で値を変え、すぐ反映して保存し、新しい値を読む。"""

    help_text = ("設定の画面です。変えた値はすぐに効き、保存されます",
                 "The settings screen. Changes take effect at once and are saved")

    def __init__(self, keys: list[str] | None = None, title: Text = ("設定", "Settings"),
                 with_key_config: bool = True) -> None:
        super().__init__(title, wrap=True)
        self._keys = keys
        self._with_key_config = with_key_config

    def on_enter(self) -> None:
        self._build()
        super().on_enter()

    def _build(self) -> None:
        settings = self.app.settings
        keys = self._keys if self._keys is not None else [s.key for s in settings.items]
        items = []
        for key in keys:
            items.append(MenuItem(key, (lambda k=key: settings.line(k)),
                                  on_select=(lambda k=key: self._select(k)),
                                  on_adjust=(lambda step, k=key: self._adjust(k, step))))
        if self._with_key_config:
            items.append(MenuItem("key_config", ("キーの割り当て", "Key settings"),
                                  on_select=lambda: self.app.push(KeyConfigScreen())))
            items.append(MenuItem("button_help", ("ボタンの説明", "Button help"),
                                  on_select=lambda: self.app.push(ButtonHelp(self))))
        self.set_items(items)

    def _changed(self, key: str, before: Any) -> None:
        settings = self.app.settings
        if settings.get(key) == before:
            self.play_ui("ui_edge")
        else:
            self.app.save_settings()
            if key.startswith(_VOLUME_PREFIX):
                self.app.audio.sample(key[len(_VOLUME_PREFIX):])
            else:
                self.play_ui("ui_move")
        self.say(settings.line(key))
        if key == "language" and settings.get(key) != before:
            # 選んだ先の言語で言う（いまの言語ではない）
            chosen = i18n.normalize(settings.get(key)) or i18n.system_language()
            self.say("次に起動したときから変わります" if chosen == "ja" else "This takes effect the next time you start")

    def _adjust(self, key: str, step: int) -> None:
        before = self.app.settings.get(key)
        self.app.settings.adjust(key, step)
        self._changed(key, before)

    def _select(self, key: str) -> None:
        """Enter: 入と切は切り替え、選択肢は次へ（最後なら最初へ）。数は左右で変える。"""
        settings = self.app.settings
        item = settings.item(key)
        before = settings.get(key)
        if isinstance(item, Toggle):
            settings.set(key, not before)
        elif isinstance(item, Choice):
            i = (item.index(before) + 1) % len(item.options)
            settings.set(key, item.options[i][0])
        elif isinstance(item, Range):
            left, right = self.app.key_reading('left'), self.app.key_reading('right')
            self.say(tr(f"{left}と{right}で変えます", f"{left} and {right} change it"))
            return
        self._changed(key, before)

    def choose(self) -> None:
        # 設定の Enter は確定の音を鳴らさない（値の音を鳴らすため）
        item = self.current
        if item is not None and item.key != "key_config" and item.on_select is not None:
            item.on_select()
            return
        super().choose()


class KeyCapture(Scene):
    """割り当てるキーを 1 つ待つ。Esc でやめる。パッドをつないでいれば、パッドのボタンも受け付ける（パッドの戻るでやめる）。"""

    captures_keys = True
    help_text = ("割り当てるキーを押す画面です", "Press the key to assign")

    def __init__(self, action_name: str, on_done: Callable[[], None] | None = None) -> None:
        self.action_name = action_name
        self._on_done = on_done

    def on_enter(self) -> None:
        label = self.app.keymap.action(self.action_name).label_text
        esc = key_reading('escape')
        if self.app.pad.connected:
            b = self.app.key_reading('pad:b')
            self.title = tr(f"{label}に割り当てるキーか、パッドのボタンを押してください。{esc}か{b}でやめます",
                            f"Press the key or gamepad button for {label}. {esc} or {b} cancels")
        else:
            self.title = tr(f"{label}に割り当てるキーを押してください。{esc}でやめます",
                            f"Press the key for {label}. {esc} cancels")
        self.say(self.title)

    def handle(self, inp: KeyInput) -> bool:
        if inp.is_modifier or inp.repeat:
            return True  # Shift だけを押した（続けて押すキーを待つ）か、押し続けたくり返し
        if inp.key in ("escape", "pad:b") and not inp.mods:
            self.play_ui("ui_cancel")
            self.say(tr("やめました", "Cancelled"))
            self.app.pop()
            return True
        if inp.mods & {"ctrl", "alt"}:
            self.play_ui("ui_error")
            self.say(tr("Ctrl と Alt との組み合わせには割り当てません。ほかのキーを押してください",
                        "Combinations with Ctrl and Alt cannot be assigned. Press another key"))
            return True
        combo = ("shift+" if "shift" in inp.mods else "") + inp.key
        keymap = self.app.keymap
        try:
            other = keymap.bind(self.action_name, combo)
        except ValueError as e:
            self.play_ui("ui_error")
            self.say(tr(f"{e}。ほかのキーを押してください", f"{e}. Press another key"))
            return True
        self.app.save_keys()
        self.play_ui("ui_confirm")
        label = keymap.action(self.action_name).label_text
        if combo.startswith("pad:"):
            button = keymap.pad_reading_for(self.action_name)
            line = tr(f"{label}を パッドの {button} にしました", f"{label} is now gamepad {button}")
            if other is not None:
                moved = keymap.pad_reading_for(other)
                other_label = keymap.action(other).label_text
                line += (tr(f"。{other_label}は パッドの {moved} になりました", f". {other_label} is now gamepad {moved}")
                         if moved else
                         tr(f"。{other_label}は パッドのボタンが無くなりました", f". {other_label} has no gamepad button now"))
        else:
            reading = keymap.reading_for(self.action_name)
            line = tr(f"{label}を {reading} にしました", f"{label} is now {reading}")
            if other is not None:
                other_label, other_key = keymap.action(other).label_text, keymap.reading_for(other)
                line += tr(f"。{other_label}は {other_key} になりました", f". {other_label} is now {other_key}")
        self.say(line)
        self.app.pop()
        if self._on_done is not None:
            self._on_done()
        return True


#: 動かす・決める・戻るが何をするか（ボタンの説明の画面で読む）
FIXED_WHAT: dict[str, Text] = {
    "up": ("上へ移る", "Move up"), "down": ("下へ移る", "Move down"),
    "left": ("左へ。値を変える項目では、値を小さくする", "Left. On a value, makes it smaller"),
    "right": ("右へ。値を変える項目では、値を大きくする", "Right. On a value, makes it larger"),
    "home": ("最初へ移る", "Go to the first"), "end": ("最後へ移る", "Go to the last"),
    "page_up": ("前へ大きく移る", "Move back a page"), "page_down": ("次へ大きく移る", "Move forward a page"),
    "confirm": ("決める", "Confirm"), "back": ("戻る", "Go back"),
}


class ButtonHelp(Scene):
    """押したパッドのボタンやキーが、何をするかを読む（動作はしない）。

    context は、この画面を開いた場面。その場面がパッドの向きに置いた動作（pad_directions）も読む。
    パッドのビーを 2 回続けて押すか、エスケープで閉じる。ビューとメニューを一緒に押しても閉じる（App が受ける）。
    """

    captures_keys = True
    title = ("ボタンの説明", "Button help")
    help_text = ("押したボタンが何をするかを聞く画面です", "Press a button to hear what it does")

    def __init__(self, context: Scene | None = None) -> None:
        self.context = context
        self._b_armed = False

    def on_enter(self) -> None:
        self.play_ui("ui_open")
        esc = key_reading('escape')
        if self.app.pad.connected:
            b = self.app.key_reading('pad:b')
            self.say(tr(f"ボタンの説明。パッドのボタンかキーを押すと、何をするかを読みます。{b}を 2 回続けて押すか、{esc}で閉じます",
                        f"Button help. Press a gamepad button or a key to hear what it does. "
                        f"Press {b} twice in a row, or {esc}, to close"))
        else:
            self.say(tr(f"ボタンの説明。キーを押すと、何をするかを読みます。{esc}で閉じます",
                        f"Button help. Press a key to hear what it does. {esc} closes"))

    def close(self) -> None:
        self.play_ui("ui_cancel")
        self.say(tr("ボタンの説明を閉じました", "Button help closed"))
        self.app.pop()

    def handle(self, inp: KeyInput) -> bool:
        if inp.is_modifier or inp.repeat:
            return True
        if inp.key == "escape" and not inp.mods:
            self.close()
            return True
        if inp.key == "pad:b":
            if self._b_armed:
                self.close()
                return True
            self._b_armed = True
            self.say(tr(f"{self.describe(inp)}。もう一度押すと、ボタンの説明を閉じます",
                        f"{self.describe(inp)}. Press it again to close button help"))
            return True
        self._b_armed = False
        self.say(self.describe(inp))
        return True

    def describe(self, inp: KeyInput) -> str:
        """「エックス、選んだ札を出す」「左、持っている強化カードを読む」。"""
        app = self.app
        keymap = app.keymap
        style = keymap.pad_style
        pad = is_pad_key(inp.key)
        if pad:
            button = inp.key[len("pad:"):]
            name = key_reading(button) if button in DIRECTIONS else pad_reading(inp.key, style)
        else:
            name = key_reading(inp.combo, style)
        action = inp.action
        ctx = self.context
        if pad and ctx is not None and not ctx.captures_keys and action in ctx.pad_directions:
            action = ctx.pad_directions[action]
        if action is None:
            what = tr("何もしません", "Does nothing")
        elif action in FIXED_WHAT:
            what = text(FIXED_WHAT[action])
            if inp.key == "pad:a":
                what += tr("。エンターと同じ", ". Same as Enter")
            elif inp.key == "pad:b":
                what += tr("。エスケープと同じ", ". Same as Escape")
        else:
            try:
                what = keymap.action(action).label_text
            except KeyError:
                what = action
        line = f"{name}{tr('、', ', ')}{what}"
        if inp.key in ("pad:back", "pad:start"):
            view, menu = pad_reading("pad:back", style), pad_reading("pad:start", style)
            line += tr(f"。{view}と{menu}を一緒に押すと、ボタンの説明を開いたり閉じたりします",
                       f". Press {view} and {menu} together to open or close button help")
        return line


class KeyConfigScreen(Menu):
    """動作ごとのキーの一覧。Enter で新しいキーを押す。最後に「すべて元に戻す」。"""

    help_text = ("キーの割り当ての画面です。動作を選んで {return}を押し、割り当てるキーを押します。"
                 "ゲームパッドのボタンも、同じように押して割り当てます",
                 "The key settings screen. Choose an action, press {return}, then press the key to assign. "
                 "Gamepad buttons are assigned the same way")

    def __init__(self, title: Text = ("キーの割り当て", "Key settings")) -> None:
        super().__init__(title, wrap=True)

    def on_enter(self) -> None:
        self._build()
        super().on_enter()

    def on_resume(self) -> None:
        self._build()
        super().on_resume()

    def _build(self) -> None:
        keymap = self.app.keymap
        items = []
        for a in keymap.actions:
            items.append(MenuItem(a.name, (lambda n=a.name: self._label(n)),
                                  on_select=(lambda n=a.name: self.app.push(KeyCapture(n)))))
        items.append(MenuItem("reset", ("すべて元に戻す", "Reset all to defaults"), on_select=self._ask_reset,
                              enabled=lambda: not keymap.is_default(),
                              disabled_reason=("いまは元のままです", "Already the defaults")))
        self.set_items(items)

    def _label(self, name: str) -> str:
        """「直前の文をもう一度、エフ 2」。パッドをつないでいれば「、パッドは 左スティックの押し込み」か「、パッドは なし」を足す。"""
        keymap = self.app.keymap
        comma = tr("、", ", ")
        line = f"{keymap.action(name).label_text}{comma}{keymap.reading_for(name)}"
        if self.app.pad.connected:
            button = keymap.pad_reading_for(name)
            line += tr(f"、パッドは {button or 'なし'}", f", gamepad {button or 'none'}")
        return line

    def _ask_reset(self) -> None:
        def reset() -> None:
            self.app.keymap.reset()
            self.app.save_keys()
            self.say(tr("キーの割り当てを元に戻しました", "Key settings reset to the defaults"))
        self.app.push(Confirm(("キーの割り当てを、すべて元に戻しますか", "Reset all key settings to the defaults?"), reset))


class SlotsScreen(Menu):
    """セーブ枠の一覧。mode は "save"（保存）か "load"（読み込み）。

    save: get_state() が (data, meta) を返す。空きの枠はそのまま、それ以外は上書きを確かめる（いいえから）。
    load: 読み込めたら、この画面を閉じてから on_loaded(LoadedSave) を呼ぶ。読めない枠は選べない。
    オートセーブを先頭に置く。
    """

    def __init__(self, mode: str, get_state: Callable[[], tuple[Any, dict]] | None = None,
                 on_loaded: Callable[[LoadedSave], None] | None = None, title: Text | None = None) -> None:
        if mode not in ("save", "load"):
            raise ValueError(mode)
        if mode == "save" and get_state is None:
            raise ValueError("save needs get_state")
        if mode == "load" and on_loaded is None:
            raise ValueError("load needs on_loaded")
        super().__init__(title or (("保存", "Save") if mode == "save" else ("読み込み", "Load")), wrap=True)
        self.mode = mode
        self._get_state = get_state
        self._on_loaded = on_loaded
        self.help_text = (("保存する枠を選ぶ画面です", "Choose a slot to save to") if mode == "save"
                          else ("読み込む枠を選ぶ画面です", "Choose a slot to load"))

    def on_enter(self) -> None:
        self._build()
        super().on_enter()

    def on_resume(self) -> None:
        self._build()
        super().on_resume()

    def _build(self) -> None:
        saves = self.app.saves
        infos = saves.slots(include_autosave=self.mode == "load")
        items = []
        for info in infos:
            if self.mode == "load":
                items.append(MenuItem(f"slot{info.slot}", saves.label(info),
                                      on_select=(lambda n=info.slot: self._load(n)),
                                      enabled=info.usable, disabled_reason=self._load_reason(info)))
            else:
                items.append(MenuItem(f"slot{info.slot}", saves.label(info),
                                      on_select=(lambda i=info: self._ask_save(i))))
        self.set_items(items)

    @staticmethod
    def _load_reason(info: SlotInfo) -> str:
        return text({EMPTY: ("空きです", "Empty"), BROKEN: ("壊れていて読み込めません", "Damaged and cannot be loaded"),
                     NEWER: ("このゲームより新しい版のデータです", "Saved by a newer version of this game")
                     }.get(info.state, ("読み込めません", "Cannot be loaded")))

    def _ask_save(self, info: SlotInfo) -> None:
        if info.state == EMPTY:
            self._save(info.slot)
            return
        label = self.app.saves.label(info)
        self.app.push(Confirm(tr(f"{label}。上書きしますか", f"{label}. Overwrite it?"), lambda: self._save(info.slot)))

    def _save(self, slot: int) -> None:
        data, meta = self._get_state()
        try:
            self.app.saves.save(slot, data, meta)
        except SaveError as e:
            self.app.error(str(e))
            return
        self.app.audio.play_ui("ui_save")
        name = self.app.saves.slot_name(slot)
        self.say(tr(f"{name}に保存しました", f"Saved to {name}"))
        self._build()

    def _load(self, slot: int) -> None:
        try:
            loaded = self.app.saves.load(slot)
        except SaveError as e:
            self.app.error(str(e))
            return
        # この画面を閉じてから渡す（on_loaded は app.reset などで遊びの場面へ移る）
        self.app.pop()
        if loaded.recovered:
            self.app.warning(tr("保存のファイルが壊れていたので、1 つ前の保存から読み込みました",
                                "The save file was damaged, so the previous save was loaded"))
        name = self.app.saves.slot_name(slot)
        self.say(tr(f"{name}を読み込みました", f"Loaded {name}"))
        self._on_loaded(loaded)
