"""土台の中心。場面のスタック、どの画面でも効くキー、読み上げ、音、設定、キー、セーブをつなぐ。

pygame を読み込まない。キーは KeyInput で handle に渡し、時間は step で進める（pygame_app がループを回す）。

1 つのキーの処理の流れ:
    どの画面でも効くキー（F1 説明、F2 読み直し、Shift+F2 さらに前、F3 状況）→ 一番上の場面 →
    場面の切り替え（処理の終わりにまとめて行う）→ 集めた文を 1 回で読む
"""
from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import i18n, storage
from .audio import Audio, AudiospaceBackend
from .i18n import tr
from .keys import FIXED_KEYS, Action, KeyMap, base_actions, key_reading
from .pad import Pad, is_pad_key, pad_reading
from .saves import AUTOSAVE, SaveError, SaveSlots
from .scene import KeyInput, Scene, make_input
from .settings import Setting, Settings, base_settings
from .speaker import Speaker
from .speech import Speech

log = logging.getLogger(__name__)

#: 2 回押しの終了で、2 回目を待つ秒数
QUIT_WINDOW_SEC = 3.0


class App:
    def __init__(self, name: str, root: Path, *,
                 actions: Iterable[Action] = (),
                 settings_items: Iterable[Setting] = (),
                 categories: Iterable[str] = (),
                 save_version: int = 1, save_slots: int = 10,
                 describe_save: Callable[[dict], str] | None = None,
                 migrate_save: Callable[[Any, int], Any] | None = None,
                 speaker: Speaker | None = None, audio_backend: Any = None,
                 clock: Callable[[], float] = time.monotonic, seed: int | None = None,
                 audio_latency: float | str = "low") -> None:
        """name: ゲームの名前（%APPDATA% の下のフォルダ名にも使う）。root: ゲームのフォルダ。

        actions: ゲームの動作（割り当てを変えられる）。settings_items: ゲームの設定の項目。
        categories: ゲームが足す音の系統。save_*: セーブ枠（SaveSlots の引数）。
        speaker、audio_backend、clock: テストで差し替える。
        seed: app.rng（ゲームが使う乱数）の種。テストで決まった並びにするときに渡す。None なら毎回ちがう
        audio_latency: 音の出力のバッファの長さ。"low"（既定。WASAPI 共有で約 22 ミリ秒）か秒（0.05 で約 61 ミリ秒）。
            長いほど、キーを押してから音が出るまでが遅れるが、Python が忙しいときに音が欠けにくい
        """
        # 土台の記録（場面の切り替え、置き場所、音を開けたか）は INFO で書く。Python の既定は WARNING より下を
        # 捨てるので、ゲームが決めていなければ INFO にする（devlog がログのファイルへ写す）
        kit_log = logging.getLogger("audiostage")
        if kit_log.level == logging.NOTSET:
            kit_log.setLevel(logging.INFO)
        self.name = name
        self.root = Path(root)
        self.clock = clock
        #: ゲームが使う乱数（目印の場所、山札を切る種など）。テストは seed で決まった並びにする
        self.rng = random.Random(seed)
        self.resource_dir = storage.resource_root(self.root)
        self.data_dir = storage.data_dir(name, self.root)
        log.info("app %s data=%s resources=%s", name, self.data_dir, self.resource_dir)

        self.speaker = speaker if speaker is not None else Speaker.auto_detect(self.resource_dir)
        self.speech = Speech(self.speaker, clock)
        self.audio = Audio([self.resource_dir / "assets" / "sounds"],
                           backend=(audio_backend if audio_backend is not None
                                    else AudiospaceBackend(latency=audio_latency)),
                           categories=categories)

        self.settings = Settings([*base_settings(), *settings_items], self.data_dir / "settings.json")
        self.settings.on_change(self._setting_changed)
        self.settings.load()
        # 言語は、ここで 1 回だけ決める（環境変数 AUDIOSTAGE_LANG、設定の言語、PC の表示言語の順）
        self.language = i18n.init(self.settings.get("language"))
        log.info("language %s", self.language)
        self.speaker.error_prefix = tr("[エラー]", "[Error]")
        self.speaker.warning_prefix = tr("[警告]", "[Warning]")
        self.settings.apply_all()

        self.keymap = KeyMap([*base_actions(), *actions], self.data_dir / "keys.json")
        self.keymap.load()
        self.keymap.pad_style = self.settings.get("pad_names")
        #: ゲームパッド（本物のパッドは pygame_app がつなぐ。テストは pad.added と pad.button で押す）
        self.pad = Pad()
        #: 窓が前にあるか（pygame_app が入れる）。裏にあるときはパッドの入力を捨てる
        self.focused = True

        self.saves = SaveSlots(self.data_dir / "saves", version=save_version, count=save_slots,
                               describe=describe_save, migrate=migrate_save)

        # 壊れていたファイルを知らせる（最初の場面の文と一緒に読む）
        for what, recovered in ((("設定", "settings"), self.settings.recovered),
                                (("キーの割り当て", "key settings"), self.keymap.recovered)):
            ja, en = what
            if recovered == "backup":
                self.warning(tr(f"{ja}のファイルが壊れていたので、1 つ前に保存したものを使います",
                                f"The {en} file was damaged, so the previously saved copy is used"))
            elif recovered == "defaults":
                self.warning(tr(f"{ja}のファイルが壊れていたので、最初の状態で始めます",
                                f"The {en} file was damaged, so the defaults are used"))

        self.stack: list[Scene] = []
        self._ops: list[tuple[str, Scene | None]] = []
        self.running = True
        self._quit_armed_at: float | None = None
        self._audio_warned = False
        #: ノイズの印を付けた回数（mark_noise）
        self.noise_marks = 0
        #: いま押し続けているキーの名前（pygame_app が入れる）
        self.held_keys: set[str] = set()
        #: 最後に処理したキー（2 回押しで終わるときに、どのキーをもう一度押すかを読む）
        self._last_key = "escape"

        #: 終わるときに呼ぶ関数
        self.on_quit: Callable[[], None] | None = None

    # --- 設定を音と読み上げへ ---

    def _setting_changed(self, key: str, value: Any) -> None:
        if key.startswith("volume_"):
            category = key[len("volume_"):]
            if category in self.audio.volumes:
                self.audio.set_volume(category, value)
        elif key == "duck_db":
            self.audio.set_duck_db(value)
        elif key == "verbosity":
            self.speech.verbosity = value
        elif key == "speech_rate":
            self.speech.rate = value
        elif key == "pad_names" and hasattr(self, "keymap"):
            self.keymap.pad_style = value

    def save_settings(self) -> None:
        if not self.settings.save():
            self.error(tr("設定を保存できませんでした", "Could not save the settings"))

    def save_keys(self) -> None:
        if not self.keymap.save():
            self.error(tr("キーの割り当てを保存できませんでした", "Could not save the key settings"))

    # --- 場面 ---

    @property
    def top(self) -> Scene | None:
        return self.stack[-1] if self.stack else None

    def push(self, scene: Scene) -> None:
        self._ops.append(("push", scene))

    def pop(self) -> None:
        self._ops.append(("pop", None))

    def replace(self, scene: Scene) -> None:
        self._ops.append(("replace", scene))

    def reset(self, scene: Scene) -> None:
        """場面を全部閉じて、scene だけにする（タイトルへ戻る、など）。"""
        self._ops.append(("reset", scene))

    def _apply_ops(self) -> None:
        # 場面の切り替えは、処理中のキーが終わってから行う（前の場面に出来事が届かないように）
        while self._ops:
            op, scene = self._ops.pop(0)
            if op == "push":
                self._enter(scene)
            elif op == "pop":
                if self.stack:
                    self.stack.pop().on_leave()
                    if self.top is not None and not self._ops:
                        self.top.on_resume()
            elif op == "replace":
                if self.stack:
                    self.stack.pop().on_leave()
                self._enter(scene)
            elif op == "reset":
                while self.stack:
                    self.stack.pop().on_leave()
                self._enter(scene)
            log.info("scene %s -> %s", op, type(self.top).__name__ if self.top else None)

    def _enter(self, scene: Scene) -> None:
        scene.app = self
        self.stack.append(scene)
        scene.on_enter()

    def back(self) -> None:
        """戻る。一番下の場面なら、2 回押しで終わる。"""
        if len(self.stack) > 1:
            self.audio.play_ui("ui_cancel")
            self.pop()
        else:
            self.request_quit()

    # --- 終わる ---

    def request_quit(self) -> None:
        now = self.clock()
        if self._quit_armed_at is not None and now - self._quit_armed_at <= QUIT_WINDOW_SEC:
            self.quit()
            return
        self._quit_armed_at = now
        key = self._last_key if is_pad_key(self._last_key) else "escape"
        name = key_reading(key, self.keymap.pad_style)
        self.speech.say(tr(f"もう一度 {name}で終わります", f"Press {name} again to quit"))

    def quit(self) -> None:
        if not self.running:
            return
        self.running = False
        self.speech.discard()
        self.speech.say_now(tr("終わります", "Quitting"))
        if self.on_quit is not None:
            try:
                self.on_quit()
            except Exception as e:  # noqa: BLE001
                log.error("on_quit failed: %s: %s", type(e).__name__, e)
        log.info("quit")

    def close(self) -> None:
        """ループを抜けた後に呼ぶ（音を閉じる）。"""
        self.audio.close()

    # --- キー ---

    @property
    def describing_pad(self) -> bool:
        """説明のキーを、パッドのボタンで読むか（設定「キーの説明」が自動で、パッドをつないでいる間）。"""
        return self.pad.connected and self.settings.values.get("key_help", "auto") == "auto"

    def key_reading(self, name: str) -> str:
        """文の中のキーの読み。動作の名前なら割り当てたキー、そうでなければキーそのもの（"pad:x" ならパッドのボタン）。

        パッドをつないでいる間（describing_pad）は、パッドのボタンで読む: エンターは「エー」、エスケープは「ビー」、
        上下左右はそのまま「上」「下」、動作は置いたボタン。ボタンの無い動作とキーは「キーボードの ジェイ」。
        """
        if self.describing_pad:
            return self._pad_key_reading(name)
        try:
            return self.keymap.reading_for(name)
        except KeyError:
            return key_reading(name, self.keymap.pad_style)

    def _pad_key_reading(self, name: str) -> str:
        km = self.keymap
        style = km.pad_style
        if is_pad_key(name):
            return pad_reading(name, style)
        try:
            button = km.pad_for(name)
        except KeyError:
            pass
        else:
            if button is not None:
                return pad_reading(button, style)
            direction = self._pad_direction_for(name)
            if direction is not None:
                return key_reading(direction)
            return tr(f"キーボードの {km.reading_for(name)}", f"keyboard {km.reading_for(name)}")
        fixed = FIXED_KEYS.get(name, name)
        if fixed in ("up", "down", "left", "right"):
            return key_reading(fixed)
        if fixed == "confirm":
            return pad_reading("pad:a", style)
        if fixed == "back":
            return pad_reading("pad:b", style)
        return tr(f"キーボードの {key_reading(name)}", f"keyboard {key_reading(name)}")

    def _pad_direction_for(self, action: str) -> str | None:
        """いまの場面で、動作を置いたパッドの向き（"left" など）。無ければ None。"""
        top = self.top
        for direction, name in (top.pad_directions.items() if top is not None else ()):
            if name == action:
                return direction
        return None

    def fill_keys(self, text: str) -> str:
        """文の中の {return} や {play_cards} を、いまのキーの読みに置き換える（パッドをつないでいればパッドのボタン）。

        場面の help_text と、メニューの intro に使う。キーの名前を文に決め打ちで書かないため。
        """
        return re.sub(r"\{([a-z][a-z0-9_+:\[\] .]*)\}", lambda m: self.key_reading(m.group(1)), text)

    def make_input(self, key: str, mods: Iterable[str] = (), repeat: bool = False) -> KeyInput:
        return make_input(key, mods, self.keymap, repeat)

    def is_held(self, action: str) -> bool:
        """動作（"up" などの固定の動作か、割り当てた動作）のキーを押し続けているか。"""
        for key, fixed in FIXED_KEYS.items():
            if fixed == action and (key in self.held_keys or key in self.pad.held):
                return True
        try:
            key = self.keymap.key_for(action)
            button = self.keymap.pad_for(action)
        except KeyError:
            return False
        if button is not None and button in self.pad.held:
            return True
        base = key[len("shift+"):] if key.startswith("shift+") else key
        return base in self.held_keys

    def handle(self, inp: KeyInput) -> bool:
        """キーを 1 つ処理して、出た文を 1 回で読む。処理したら True。終わった後は何もしない。"""
        if not self.running:
            return False
        if not inp.is_modifier:
            self._last_key = inp.key
        top = self.top
        if self._quit_armed_at is not None and not (inp.action == "back" and len(self.stack) <= 1):
            if not inp.is_modifier:
                self._quit_armed_at = None
        if (top is not None and not top.captures_keys and is_pad_key(inp.key)
                and inp.action in top.pad_directions):
            # 場面がパッドの向きに置いた動作（手札の左で強化カードを読む など）。押し続けてもくり返さない
            if inp.repeat:
                return True
            inp = replace(inp, action=top.pad_directions[inp.action])
        handled = False
        if top is not None and top.captures_keys:
            handled = top.handle(inp)
        elif inp.action in ("help", "repeat", "repeat_older", "status", "mark_noise"):
            self._global(inp.action)
            handled = True
        elif top is not None:
            handled = top.handle(inp)
            if not handled and inp.action == "back":
                self.back()
                handled = True
        elif inp.action == "back":
            self.request_quit()
            handled = True
        self._apply_ops()
        self.speech.flush()
        return handled

    def _global(self, action: str) -> None:
        top = self.top
        if action == "repeat":
            self.speech.repeat()
        elif action == "repeat_older":
            self.speech.repeat(older=True)
        elif action == "status":
            self.speech.say(top.status_text() if top else "")
        elif action == "help":
            self.speech.say(self.help_text())
        elif action == "mark_noise":
            # ゲームが keys.noise_mark_action を足したときだけ届く。ログに直前の音の記録を残す
            self.noise_marks += 1
            log.warning("ノイズの印 %d（%s）: %s", self.noise_marks, type(top).__name__ if top else "画面なし",
                        self.audio.noise_report())
            self.speech.say(tr(f"ノイズの印 {self.noise_marks} を付けました", f"Noise mark {self.noise_marks} added"))

    def help_text(self) -> str:
        top = self.top
        lines: list[str] = []
        if top is not None:
            if top.title:
                lines.append(top.title_text)
            if top.help_text:
                lines.append(self.fill_keys(top.help_text_now))
            lines += top.keys_help()
        r = self.key_reading
        pad = self.describing_pad
        globals_ = (("help", ("この説明", "this help")), ("repeat", ("直前の文をもう一度", "the last message again")),
                    ("repeat_older", ("さらに前", "earlier messages")), ("status", ("いまの状況", "the current status")))
        shown = [(name, what) for name, what in globals_
                 if not pad or self.keymap.pad_for(name) is not None]   # パッドで説明するときは、ボタンのある物だけ
        if shown:
            if i18n.is_japanese():
                lines.append("、".join(f"{r(name)}で{what[0]}" for name, what in shown) + "を読みます")
            else:
                lines.append(", ".join(f"{r(name)} reads {what[1]}" for name, what in shown))
        if pad:
            lines.append(tr("上下左右は、十字キーか左スティックです", "Up, down, left and right are the D-pad or the left stick"))
            lines.append(tr(f"{r('pad:back')}と{r('pad:start')}を一緒に押すと、押したボタンが何をするかを聞けます",
                            f"Press {r('pad:back')} and {r('pad:start')} together to hear what each button does"))
        return tr("。", ". ").join(lines)

    # --- 時間 ---

    def pad_update(self) -> None:
        """パッドの知らせと入力を受け取って処理する（step の初めに呼ぶ。テストは直接呼んでよい）。"""
        for kind, name in self.pad.take_notices():
            if kind == "added":
                notice = tr("ゲームパッドが使えます", "Gamepad connected")
                if self.describing_pad:
                    notice += tr("。説明はパッドのボタンで読みます", ". Help now names the gamepad buttons")
            else:
                notice = tr("ゲームパッドが外れました", "Gamepad disconnected")
                if not self.pad.connected and self.settings.values.get("key_help", "auto") == "auto":
                    notice += tr("。説明はキーボードのキーに戻します", ". Help names the keyboard keys again")
            self.speech.say(notice, polite=True)
        if not self.focused:
            self.pad.release_all()
            return
        for key, repeat in self.pad.take(self.clock()):
            if not repeat and self._button_help_combo(key):
                continue
            inp = self.make_input(key, (), repeat)
            if not repeat:
                top = self.top
                mapped = top.pad_directions.get(inp.action) if top is not None and not top.captures_keys else None
                log.info("pad %s -> %s%s", key, inp.action, f" -> {mapped}" if mapped else "")
            self.handle(inp)
            if not self.running:
                return

    def _button_help_combo(self, key: str) -> bool:
        """ビューとメニュー（PS のクリエイトとオプション）を一緒に押したら、ボタンの説明の画面を開く（開いていれば閉じる）。"""
        pair = ("pad:back", "pad:start")
        if key not in pair or (pair[1] if key == pair[0] else pair[0]) not in self.pad.held:
            return False
        from .screens import ButtonHelp
        top = self.top
        log.info("pad %s with the other center button -> button help", key)
        if isinstance(top, ButtonHelp):
            top.close()
        else:
            self.push(ButtonHelp(top))
        self._apply_ops()
        self.speech.flush()
        return True

    def rumble(self, strength: float = 0.5, seconds: float = 0.15, high: float | None = None) -> None:
        """パッドを震わせる（設定「ゲームパッドの振動」が切なら何もしない）。strength は低い音のモーター、
        high は高い音のモーター（省くと strength と同じ）。どちらも 0〜1。"""
        if not self.pad.connected or not self.settings.get("pad_rumble"):
            return
        self.pad.rumble(strength, strength if high is None else high, seconds)

    def step(self, dt: float) -> None:
        """時間を dt 秒進める（毎フレーム）。"""
        self.pad_update()
        if not self.running:
            return
        # 一番上から下へ、時間を止める場面（pauses_world）に当たるまでを、下から順に update する
        start = len(self.stack) - 1
        while start > 0 and not self.stack[start].pauses_world:
            start -= 1
        for scene in list(self.stack[max(start, 0):]):
            scene.update(dt)
        self._apply_ops()
        self.audio.update()
        if self.audio.failed and not self._audio_warned:
            self._audio_warned = True
            self.warning(tr("音を出せませんでした。音なしで続けます", "Could not start the sound. Continuing without sound"),
                         polite=True)
        self.speech.flush()
        self.audio.set_ducked(self.speech.is_speaking())

    def start(self, scene: Scene) -> None:
        """最初の場面を入れる（run の前に呼ぶ）。"""
        self.push(scene)
        self._apply_ops()
        self.speech.flush()

    # --- 知らせ ---

    def error(self, text: str) -> None:
        self.audio.play_ui("ui_error")
        self.speech.say(f"{self.speaker.error_prefix} {text}")

    def warning(self, text: str, polite: bool = False) -> None:
        self.speech.say(f"{self.speaker.warning_prefix} {text}", polite)

    def autosave(self, data: Any, meta: dict | None = None) -> bool:
        """オートセーブ。黙って保存し、保存の音だけ鳴らす。失敗したら [エラー] を読む。"""
        try:
            self.saves.save(AUTOSAVE, data, meta)
        except SaveError as e:
            self.error(tr(f"オートセーブ: {e}", f"Autosave: {e}"))
            return False
        self.audio.play_ui("ui_save")
        return True
