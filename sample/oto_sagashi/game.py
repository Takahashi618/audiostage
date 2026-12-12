"""音さがし: 広場のどこかで鳴っている目印の音を、歩いて探す。5 つ見つけると終わり。

audiostage の見本。土台の使い方を 1 か所で見られるように、なるべく素直に書く。

- 広場は東西と南北に -8 から 8 メートル。向きは北に固定（上で北、下で南、左で西、右で東へ 1 メートル）
- 目印の音は、目印の場所に置いた 3D の音（audiospace）。近づくと大きくなる
- スペースで、目印の方角と距離を読む
- 目印の場所に着くと見つけたことになり、次の目印が鳴り始める。見つけるたびにオートセーブ
- Esc で一時停止のメニュー（続ける、保存する、設定、遊び方、タイトルへ戻る）
- 読む文は日本語と英語の両方で書く。組み立てる文は tr("日本語", "English")、import のときに決まる文（表、題、
  項目の名前）は ("日本語", "English") の組（どちらの言語で読むかは、土台が起動のときに決める）
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from audiostage import (Action, App, Confirm, KeyInput, Menu, MenuItem, Scene, SettingsScreen,
                            SlotsScreen, TextScreen)
from audiostage.i18n import join, text, tr
from audiostage.saves import AUTOSAVE
from audiostage.settings import volume_setting

from . import synth

NAME = "OtoSagashi"
TITLE = ("音さがし", "Sound Seeker")
#: 広場の端（-FIELD から FIELD メートル）
FIELD = 8
#: 見つける数
GOAL = 5
#: 次の目印は、いる所からこの距離より遠くに置く
MIN_DISTANCE = 5.0
#: 押し続けたとき、1 歩ごとに待つ秒数
STEP_INTERVAL = 0.25
SAVE_VERSION = 1

MOVES = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}
DIRECTIONS = [("東", "east"), ("北東", "northeast"), ("北", "north"), ("北西", "northwest"),
              ("西", "west"), ("南西", "southwest"), ("南", "south"), ("南東", "southeast")]

HOW_TO_PLAY = [
    ("広場のどこかで、目印の音が鳴っています。音の方へ歩いて、目印の場所に着くと見つけたことになります",
     "A beacon is sounding somewhere in the square. Walk toward the sound; reaching its spot finds it"),
    ("5 つ見つけると終わりです", "Find 5 to finish"),
    ("向きは北に固定です。上で北、下で南、左で西、右で東へ 1 メートル歩きます。押し続けると続けて歩きます",
     "You always face north. Up, Down, Left and Right walk 1 meter north, south, west and east. "
     "Hold a key to keep walking"),
    ("前の音は前から、左の音は左から聞こえます。近づくと大きくなります",
     "Sounds ahead come from the front, sounds to the left from the left. They get louder as you get closer"),
    ("スペースで、目印の方角と距離を読みます", "Space reads the direction and distance of the beacon"),
    ("エスケープで一時停止のメニューを開きます。保存と設定はそこからできます",
     "Escape opens the pause menu. Save and settings are there"),
    ("エフ 1 でその画面の説明、エフ 2 で直前の文をもう一度、エフ 3 でいまの状況を読みます",
     "F1 reads help for the screen, F2 repeats the last message, F3 reads the current status"),
    ("ゲームパッドでも遊べます。十字キーか左スティックで歩き、X で目印を聞き、B で一時停止のメニューを開きます。"
     "パッドをつないでいる間は、エフ 1 の説明もパッドのボタンで読みます",
     "You can also play with a gamepad. Walk with the D-pad or the left stick, press X to hear the beacon, "
     "and B to open the pause menu. While a gamepad is connected, F1 help names the gamepad buttons"),
]


def direction_text(dx: float, dy: float) -> str:
    """東を 0 度として、8 つの方角で言う。"""
    angle = math.degrees(math.atan2(dy, dx)) % 360
    return text(DIRECTIONS[int((angle + 22.5) // 45) % 8])


def meters(value: float) -> str:
    """「3 メートル」「3 meters」。"""
    n = f"{value:.0f}"
    return tr(f"{n} メートル", f"{n} meter" if n == "1" else f"{n} meters")


def place_text(x: int, y: int) -> str:
    """「北へ 3 メートル、東へ 2 メートル」（広場のまんなかから）。"""
    if x == 0 and y == 0:
        return tr("まんなか", "the center")
    parts = []
    if y:
        parts.append(tr(f"{'北' if y > 0 else '南'}へ {meters(abs(y))}",
                        f"{meters(abs(y))} {'north' if y > 0 else 'south'}"))
    if x:
        parts.append(tr(f"{'東' if x > 0 else '西'}へ {meters(abs(x))}",
                        f"{meters(abs(x))} {'east' if x > 0 else 'west'}"))
    return join(parts)


@dataclass
class State:
    """遊びの状態（そのまま保存する）。"""

    x: int = 0
    y: int = 0
    tx: int = 0
    ty: int = 0
    found: int = 0
    steps: int = 0
    probes: int = 0
    seconds: float = 0.0

    def distance(self) -> float:
        return math.hypot(self.tx - self.x, self.ty - self.y)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "State":
        """保存したものから作る。形が合わなければ ValueError。"""
        if not isinstance(data, dict):
            raise ValueError("not a dict")
        state = cls()
        for key in ("x", "y", "tx", "ty", "found", "steps", "probes"):
            v = data.get(key)
            if not isinstance(v, int) or isinstance(v, bool):
                raise ValueError(key)
            setattr(state, key, v)
        seconds = data.get("seconds", 0.0)
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds < 0:
            raise ValueError("seconds")
        state.seconds = float(seconds)
        for v in (state.x, state.y, state.tx, state.ty):
            if abs(v) > FIELD:
                raise ValueError("outside the field")
        if not 0 <= state.found < GOAL:
            raise ValueError("found")
        return state


def new_target(state: State, rng: random.Random) -> None:
    """次の目印を、いる所から MIN_DISTANCE より遠くに置く。"""
    while True:
        tx, ty = rng.randint(-FIELD, FIELD), rng.randint(-FIELD, FIELD)
        if math.hypot(tx - state.x, ty - state.y) >= MIN_DISTANCE:
            state.tx, state.ty = tx, ty
            return


class Field(Scene):
    """広場（遊ぶ場面）。"""

    title = ("広場", "The square")
    help_text = ("目印の音を探して歩く場面です", "Walk around and look for the beacon")

    def __init__(self, state: State, rng: random.Random | None = None, intro: bool = False) -> None:
        self.state = state
        self.rng = rng or random.Random()
        self._intro = intro
        self.beacon: int | None = None
        self._last_step = -math.inf

    # --- 入る、出る ---

    def on_enter(self) -> None:
        audio = self.app.audio
        audio.set_listener((self.state.x, self.state.y, 0.0), 0.0)
        audio.play_bgm("bgm", gain=0.6)
        self.say(self.title_text)
        if self._intro and self.verbosity != "brief":
            probe = self.app.key_reading('probe')
            self.say(tr(f"目印の音を {GOAL} つ探します。矢印キーで歩き、{probe}で方角と距離を聞きます",
                        f"Find {GOAL} beacons. Walk with the arrow keys; {probe} tells you the direction and distance"))
        self._start_beacon()

    def on_resume(self) -> None:
        self.app.audio.set_gain(self.beacon, 1.0, ramp_ms=150)
        super().on_resume()

    def on_leave(self) -> None:
        self._stop_beacon()
        self.app.audio.stop_bgm()

    def pause_sounds(self) -> None:
        """一時停止のメニューの間は、目印を黙らせる（読み上げと重ならないように）。"""
        self.app.audio.set_gain(self.beacon, 0.0, ramp_ms=150)

    # --- 目印の音 ---

    def _start_beacon(self) -> None:
        if self.beacon is not None or not self.app.audio.ready:
            return
        self.beacon = self.app.audio.play("beacon", "beacon", position=(self.state.tx, self.state.ty, 0.0),
                                          loop=True)

    def _stop_beacon(self) -> None:
        if self.beacon is not None:
            self.app.audio.stop(self.beacon, fade_ms=80)
            self.beacon = None

    def update(self, dt: float) -> None:
        self.state.seconds += dt
        # 音は裏で開くので、開く前に入ったときは、開いてから鳴らす
        self._start_beacon()

    # --- キー ---

    def on_action(self, action: str, inp: KeyInput) -> bool:
        if action in MOVES:
            self.walk(*MOVES[action], repeat=inp.repeat)
            return True
        if action == "probe":
            self.probe()
            return True
        if action == "back":
            self.pause_sounds()
            self.app.push(PauseMenu(self))
            return True
        return False

    def walk(self, dx: int, dy: int, repeat: bool = False) -> None:
        now = self.app.clock()
        if repeat and now - self._last_step < STEP_INTERVAL:
            return
        self._last_step = now
        s = self.state
        nx, ny = s.x + dx, s.y + dy
        if abs(nx) > FIELD or abs(ny) > FIELD:
            self.play_ui("ui_edge")
            if not repeat:
                self.say(tr("壁です", "Wall"))
                self.app.rumble(0.6, 0.12)   # ゲームパッドなら、壁に当たった手応えを返す
            return
        s.x, s.y = nx, ny
        s.steps += 1
        self.app.audio.play("step", "se", spatialise=False, gain=0.8)
        self.app.audio.set_listener((s.x, s.y, 0.0))
        if (s.x, s.y) == (s.tx, s.ty):
            self.found()
        elif self.verbosity == "full":
            self.say(meters(s.distance()))

    def probe(self) -> None:
        s = self.state
        s.probes += 1
        self.say(join([direction_text(s.tx - s.x, s.ty - s.y), meters(s.distance())]))

    def found(self) -> None:
        s = self.state
        self._stop_beacon()
        self.app.audio.play("found", "se", spatialise=False)
        s.found += 1
        if s.found >= GOAL:
            self.finish()
            return
        left = GOAL - s.found
        self.say(tr(f"見つけました。あと {left} つです", f"Found it. {left} to go"))
        new_target(s, self.rng)
        self._start_beacon()
        self.app.autosave(s.to_dict(), {"found": s.found})

    def finish(self) -> None:
        s = self.state
        minutes, seconds = divmod(int(s.seconds), 60)
        # 終わった遊びを「つづきから」で読まないように、オートセーブを消す
        self.app.saves.delete(AUTOSAVE)
        lines = [tr(f"{GOAL} つ全部見つけました", f"You found all {GOAL}"),
                 tr(f"歩いた数 {s.steps} 歩", f"Steps: {s.steps}"),
                 tr(f"方角を聞いた数 {s.probes} 回", f"Direction checks: {s.probes}"),
                 tr(f"かかった時間 {minutes} 分 {seconds} 秒", f"Time: {minutes} min {seconds} s")]
        self.app.replace(TextScreen(("結果", "Results"), lines, on_close=lambda: self.app.reset(TitleMenu()),
                                    button=("タイトルへ", "Back to title")))

    # --- 読む文 ---

    def status_text(self) -> str:
        s = self.state
        place, left = place_text(s.x, s.y), GOAL - s.found
        return tr(f"広場。いる場所は {place}。見つけた数 {s.found}、あと {left}",
                  f"The square. You are at {place}. Found {s.found}, {left} to go")

    def keys_help(self) -> list[str]:
        r = self.app.key_reading
        up, down, left, right = r('up'), r('down'), r('left'), r('right')
        return [tr(f"{up}、{down}、{left}、{right}で、北、南、西、東へ 1 メートル歩きます",
                   f"{up}, {down}, {left} and {right} walk 1 meter north, south, west and east"),
                tr(f"{r('probe')}で目印の方角と距離を聞きます", f"{r('probe')} tells you the direction and distance"),
                tr(f"{r('escape')}で一時停止のメニューを開きます", f"{r('escape')} opens the pause menu")]


HOWTO_TITLE = ("遊び方", "How to play")


class PauseMenu(Menu):
    def __init__(self, field: Field) -> None:
        self.field = field
        super().__init__(("一時停止", "Paused"), [
            MenuItem("resume", ("続ける", "Resume"), on_select=self._resume),
            MenuItem("save", ("保存する", "Save"), on_select=self._save),
            MenuItem("settings", ("設定", "Settings"), on_select=lambda: self.app.push(settings_screen())),
            MenuItem("howto", HOWTO_TITLE, on_select=lambda: self.app.push(TextScreen(HOWTO_TITLE, HOW_TO_PLAY))),
            MenuItem("title", ("タイトルへ戻る", "Back to title"), on_select=self._ask_title),
        ], help_text=("遊びを止めているあいだのメニューです", "The menu while the game is paused"))

    def _resume(self) -> None:
        self.app.pop()

    def _save(self) -> None:
        state = self.field.state
        self.app.push(SlotsScreen("save", get_state=lambda: (state.to_dict(), {"found": state.found})))

    def _ask_title(self) -> None:
        self.app.push(Confirm(("タイトルへ戻りますか。進み具合は、目印を見つけるたびに自動で保存しています",
                               "Go back to the title? Progress is saved automatically each time you find a beacon"),
                              lambda: self.app.reset(TitleMenu())))


class TitleMenu(Menu):
    def __init__(self) -> None:
        super().__init__(TITLE, [
            MenuItem("new", ("はじめから", "New game"), on_select=self._new),
            MenuItem("continue", ("つづきから", "Continue"), on_select=self._continue,
                     enabled=self._has_save, disabled_reason=("保存したデータがありません", "No saved data")),
            MenuItem("settings", ("設定", "Settings"), on_select=lambda: self.app.push(settings_screen())),
            MenuItem("howto", HOWTO_TITLE, on_select=lambda: self.app.push(TextScreen(HOWTO_TITLE, HOW_TO_PLAY))),
            MenuItem("quit", ("終わる", "Quit"), on_select=lambda: self.app.quit()),
        ], intro=("目印の音を探して歩くゲームです", "A game of walking around to find a sound"),
            help_text=("タイトルの画面です", "The title screen"))

    def _has_save(self) -> bool:
        return any(info.usable for info in self.app.saves.slots())

    def _new(self) -> None:
        state = State()
        new_target(state, self.app.rng)
        self.app.reset(Field(state, self.app.rng, intro=True))

    def _continue(self) -> None:
        self.app.push(SlotsScreen("load", on_loaded=self._loaded))

    def _loaded(self, save) -> None:
        try:
            state = State.from_dict(save.data)
        except ValueError:
            self.app.error(tr("このデータは中身が読めませんでした", "This save could not be read"))
            return
        self.app.reset(Field(state, self.app.rng))


def settings_screen() -> SettingsScreen:
    """設定の画面。目印の音量を、ほかの音量の後ろに並べる。"""
    keys = ["volume_master", "volume_bgm", "volume_beacon", "volume_se", "volume_ui",
            "duck_db", "verbosity", "menu_position", "speech_rate", "pad_names", "pad_rumble", "key_help",
            "language"]
    return SettingsScreen(keys=keys)


def describe_save(meta: dict) -> str:
    found = meta.get('found', 0)
    return tr(f"見つけた数 {found}", f"found {found}")


def make_app(root: Path, seed: int | None = None, **kwargs: Any) -> App:
    """音さがしの App を作る（テストは speaker などを差し替え、seed で目印の場所を決まった並びにする）。"""
    app = App(NAME, root,
              actions=[Action("probe", ("目印の方角と距離を聞く", "Hear the beacon's direction and distance"),
                              "space", pad="pad:x")],
              settings_items=[volume_setting("beacon", ("目印の音量", "Beacon volume"))],
              categories=["beacon"],
              save_version=SAVE_VERSION, describe_save=describe_save, seed=seed, **kwargs)
    for name, factory in synth.SOUNDS.items():
        app.audio.add_sound(name, factory)
    return app
